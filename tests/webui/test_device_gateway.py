from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from websockets.datastructures import Headers
from websockets.http11 import Request

from nanobot.bus.queue import MessageBus
from nanobot.channels.websocket import WebSocketChannel, WebSocketConfig
from nanobot.webui.devices import DeviceRegistry
from nanobot.webui.gateway_services import build_gateway_services
from nanobot.webui.gateway_tokens import GatewayGrant


class _Connection:
    remote_address = ("198.51.100.7", 41234)

    @staticmethod
    def respond(status: int, body: str):
        return SimpleNamespace(status_code=status, body=body.encode())


class _BootstrapRequest:
    def __init__(self, headers: dict[str, str]) -> None:
        self.headers = headers


def _services(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    admin_secret: str = "administrator-secret",
    device_runtimes=None,
):
    registry_path = tmp_path / "webui" / "devices.json"
    monkeypatch.setattr(
        "nanobot.webui.gateway_services.DeviceRegistry",
        lambda: DeviceRegistry(registry_path),
    )
    config = WebSocketConfig(
        enabled=True,
        host="0.0.0.0",
        device_isolation=True,
        device_enrollment_secret="join-code",
        token_issue_secret=admin_secret,
    )
    return build_gateway_services(
        config=config,
        bus=MessageBus(),
        session_manager=None,
        static_dist_path=None,
        workspace_path=tmp_path / "legacy-workspace",
        default_restrict_to_workspace=True,
        runtime_model_name="deepseek-chat",
        runtime_surface="browser",
        runtime_capabilities_overrides=None,
        device_runtimes=device_runtimes,
    )


def test_device_bootstrap_enrols_once_and_scopes_short_lived_grants(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    services = _services(tmp_path, monkeypatch)
    first = services.http._handle_bootstrap(
        _Connection(),
        _BootstrapRequest({"X-Nanobot-Auth": "join-code", "Host": "bot.example"}),
    )
    first_body = json.loads(first.body)

    assert first.status_code == 200
    assert first_body["device_isolation"] is True
    assert first_body["role"] == "user"
    assert first_body["device_token"].startswith("nbdv_")
    assert first_body["insecure_transport_warning"] is True
    grant = services.tokens.issued_tokens[first_body["token"]]
    assert isinstance(grant, GatewayGrant)
    assert grant.principal.id == first_body["principal_id"]

    second = services.http._handle_bootstrap(
        _Connection(),
        _BootstrapRequest({
            "X-Nanobot-Device-Token": first_body["device_token"],
            "Host": "bot.example",
            "X-Forwarded-Proto": "https",
        }),
    )
    second_body = json.loads(second.body)

    assert second_body["principal_id"] == first_body["principal_id"]
    assert "device_token" not in second_body
    assert second_body["insecure_transport_warning"] is False


@pytest.mark.asyncio
async def test_user_token_cannot_mutate_admin_settings_and_fails_closed_without_runtime(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    services = _services(tmp_path, monkeypatch)
    response = services.http._handle_bootstrap(
        _Connection(),
        _BootstrapRequest({"X-Nanobot-Auth": "join-code"}),
    )
    token = json.loads(response.body)["token"]
    headers = Headers([("Authorization", f"Bearer {token}")])

    mutation = await services.http.dispatch(
        _Connection(),
        Request(path="/api/settings/provider/update?provider=deepseek", headers=headers),
    )
    provider_models = await services.http.dispatch(
        _Connection(),
        Request(path="/api/settings/provider-models?provider=deepseek", headers=headers),
    )
    mcp_list = await services.http.dispatch(
        _Connection(),
        Request(path="/api/settings/mcp-presets", headers=headers),
    )
    version_check = await services.http.dispatch(
        _Connection(),
        Request(path="/api/settings/version-check", headers=headers),
    )
    sessions = await services.http.dispatch(
        _Connection(),
        Request(path="/api/sessions", headers=headers),
    )
    workspaces = await services.http.dispatch(
        _Connection(),
        Request(path="/api/workspaces", headers=headers),
    )

    assert mutation.status_code == 403
    assert provider_models.status_code == 403
    assert mcp_list.status_code == 503
    assert version_check.status_code == 503
    assert sessions.status_code == 503
    assert workspaces.status_code == 503


def test_admin_secret_never_enrols_an_ordinary_device(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    services = _services(tmp_path, monkeypatch)

    response = services.http._handle_bootstrap(
        _Connection(),
        _BootstrapRequest({"X-Nanobot-Auth": "administrator-secret"}),
    )
    body = json.loads(response.body)

    assert body["role"] == "admin"
    assert body["principal_id"] == "legacy-owner"
    assert "device_token" not in body


def test_device_isolation_cannot_disable_websocket_authentication() -> None:
    with pytest.raises(ValueError, match="requires websocket_requires_token"):
        WebSocketConfig(
            device_isolation=True,
            device_enrollment_secret="join-code",
            websocket_requires_token=False,
        )


def test_enrolment_secret_only_counts_as_public_auth_when_isolation_is_enabled() -> None:
    with pytest.raises(ValueError, match="no static token"):
        WebSocketConfig(
            host="0.0.0.0",
            device_enrollment_secret="unused-join-code",
        )


def test_device_websocket_fails_closed_without_personal_runtime(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    services = _services(tmp_path, monkeypatch)
    response = services.http._handle_bootstrap(
        _Connection(),
        _BootstrapRequest({"X-Nanobot-Auth": "join-code"}),
    )
    token = json.loads(response.body)["token"]
    channel = WebSocketChannel(
        WebSocketConfig(device_isolation=True),
        MessageBus(),
        gateway=services,
    )
    connection = _Connection()

    rejected = channel._authorize_websocket_handshake(connection, {"token": [token]})

    assert rejected.status_code == 503
    assert connection not in channel._conn_principals


def test_legacy_admin_token_route_is_closed_without_an_admin_secret(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    services = _services(tmp_path, monkeypatch, admin_secret="")

    response = services.http._handle_token_issue(
        _Connection(),
        _BootstrapRequest({}),
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_device_settings_hide_admin_state_and_use_device_usage(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from nanobot.config.loader import load_config, save_config
    from nanobot.webui.personal_runtime import normalize_personal_runtime_config
    from nanobot.webui.token_usage import record_token_usage

    config_path = tmp_path / "config.json"
    monkeypatch.setattr("nanobot.config.loader._current_config_path", config_path)
    monkeypatch.setattr(
        "nanobot.webui.token_usage.get_webui_dir",
        lambda: tmp_path / "global-webui",
    )
    config = load_config(config_path)
    config.agents.defaults.workspace = str(tmp_path / "administrator-workspace")
    config.providers.deepseek.api_key = "sk-administrator-secret"
    config.tools.integrations.github.token = "github-administrator-secret"
    save_config(config, config_path)

    personal_usage_path = tmp_path / "device" / "token-usage.json"
    record_token_usage({"prompt_tokens": 900, "completion_tokens": 100})
    record_token_usage(
        {"prompt_tokens": 9, "completion_tokens": 1},
        state_path=personal_usage_path,
    )

    class _DeviceRuntimes:
        @staticmethod
        def personal_config(_principal):
            return normalize_personal_runtime_config({
                "integrations": {"github": {"token": "github-device-secret"}},
            })

        @staticmethod
        def usage_state_path(_principal):
            return personal_usage_path

    services = _services(
        tmp_path,
        monkeypatch,
        device_runtimes=_DeviceRuntimes(),
    )
    bootstrap = services.http._handle_bootstrap(
        _Connection(),
        _BootstrapRequest({"X-Nanobot-Auth": "join-code"}),
    )
    token = json.loads(bootstrap.body)["token"]
    headers = Headers([("Authorization", f"Bearer {token}")])

    response = await services.http.dispatch(
        _Connection(),
        Request(path="/api/settings", headers=headers),
    )
    usage_response = await services.http.dispatch(
        _Connection(),
        Request(path="/api/settings/usage", headers=headers),
    )
    body = json.loads(response.body)
    usage = json.loads(usage_response.body)

    assert response.status_code == 200
    assert body["personal_runtime"] is True
    assert body["providers"][0]["api_key_hint"] is None
    assert body["runtime"]["config_path"] == "Administrator managed"
    assert body["runtime"]["workspace_path"] == "Personal device workspace"
    assert body["integrations"]["github"]["token_hint"] == "••••"
    serialized = json.dumps(body)
    assert "sk-administrator-secret" not in serialized
    assert "github-administrator-secret" not in serialized
    assert str(tmp_path / "administrator-workspace") not in serialized
    assert body["usage"]["total_tokens"] == 10
    assert usage["total_tokens"] == 10
