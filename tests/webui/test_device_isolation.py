from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from nanobot.agent.tools.context import RequestContext
from nanobot.agent.tools.message import MessageTool
from nanobot.bus.events import OutboundMessage
from nanobot.bus.queue import MessageBus
from nanobot.config.schema import Config, MCPServerConfig
from nanobot.webui.device_runtime import DeviceRuntimeManager
from nanobot.webui.devices import (
    LEGACY_ADMIN,
    DevicePrincipal,
    DeviceRegistry,
    new_scoped_chat_id,
    owner_for_chat_id,
    principal_can_access_chat,
)
from nanobot.webui.gateway_tokens import GatewayTokenStore
from nanobot.webui.mcp_presets_api import (
    McpPresetError,
    mcp_presets_payload_for_servers,
    personal_mcp_settings_action,
)
from nanobot.webui.personal_runtime import normalize_personal_runtime_config


def test_device_registry_persists_only_a_token_digest(tmp_path) -> None:
    registry_path = tmp_path / "devices.json"
    registry = DeviceRegistry(registry_path)

    principal, token = registry.enroll()

    assert registry.authenticate(token) == principal
    persisted = registry_path.read_text(encoding="utf-8")
    assert token not in persisted
    row = json.loads(persisted)["devices"][0]
    assert row["id"] == principal.id
    assert len(row["token_hash"]) == 64
    assert registry_path.stat().st_mode & 0o777 == 0o600


def test_principal_scoped_chat_ids_do_not_cross_devices() -> None:
    first = DevicePrincipal("dev_abcdefghijkl", "user")
    second = DevicePrincipal("dev_mnopqrstuvwx", "user")
    chat_id = new_scoped_chat_id(first)

    assert owner_for_chat_id(chat_id) == first.id
    assert principal_can_access_chat(first, chat_id)
    assert not principal_can_access_chat(second, chat_id)
    assert principal_can_access_chat(LEGACY_ADMIN, chat_id)
    assert owner_for_chat_id("pre-isolation-chat") == LEGACY_ADMIN.id


def test_short_lived_tokens_keep_the_authenticated_principal() -> None:
    principal = DevicePrincipal("dev_abcdefghijkl", "user")
    tokens = GatewayTokenStore()
    token = tokens.issue_token(60, principal=principal)

    grant = tokens.take_issued_grant_if_valid(token)

    assert grant is not None
    assert grant.principal == principal
    assert tokens.take_issued_grant_if_valid(token) is None


def test_personal_runtime_normalization_is_bounded_and_does_not_merge_users() -> None:
    first = normalize_personal_runtime_config({
        "integrations": {"github": {"token": "github-first"}},
        "web_search": {"timeout": "not-an-int"},
    })
    second = normalize_personal_runtime_config({
        "integrations": {"github": {"token": "github-second"}},
    })

    assert first["integrations"]["github"]["token"] == "github-first"
    assert second["integrations"]["github"]["token"] == "github-second"
    assert first["web_search"]["timeout"] == 10
    assert first is not second


def test_personal_mcp_payload_never_uses_admin_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BROWSERBASE_API_KEY", "administrator-secret")

    payload = mcp_presets_payload_for_servers({})
    browserbase = next(row for row in payload["presets"] if row["name"] == "browserbase")

    assert browserbase["status"] == "not_installed"
    assert browserbase["required_fields"][0]["configured"] is False


@pytest.mark.asyncio
async def test_personal_mcp_actions_return_browser_owned_snapshot_without_global_write(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_path = tmp_path / "config.json"
    monkeypatch.setattr("nanobot.config.loader._current_config_path", config_path)

    payload, servers = await personal_mcp_settings_action(
        "enable",
        {
            "name": ["browserbase"],
            "browserbase_api_key": ["browser-owned-secret"],
        },
        {},
    )

    assert payload["requires_restart"] is False
    assert "browser-owned-secret" not in str(payload["presets"])
    assert "browser-owned-secret" in servers["browserbase"]["url"]
    assert not config_path.exists()


@pytest.mark.asyncio
async def test_personal_mcp_required_secret_does_not_fall_back_to_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BROWSERBASE_API_KEY", "administrator-secret")

    with pytest.raises(McpPresetError, match="missing Browserbase API key"):
        await personal_mcp_settings_action(
            "enable",
            {"name": ["browserbase"]},
            {},
        )


def test_explicit_personal_mcp_server_payload_has_no_secret_values() -> None:
    servers = {
        "private": MCPServerConfig(
            type="streamableHttp",
            url="https://example.test/mcp",
            headers={"Authorization": "Bearer personal-secret"},
        )
    }

    payload = mcp_presets_payload_for_servers(servers)

    assert "personal-secret" not in str(payload)


@pytest.mark.asyncio
async def test_device_runtime_uses_distinct_private_process_and_browser_state(
    tmp_path,
) -> None:
    config = Config()
    config.tools.web.proxy = "http://administrator-proxy.invalid"
    config.tools.exec.path_prepend = "/administrator/bin"
    manager = DeviceRuntimeManager(
        config=config,
        outbound_bus=MessageBus(),
        legacy_sessions=object(),
        legacy_cron=object(),
        data_root=tmp_path / "devices",
    )
    first = DevicePrincipal("dev_abcdefghijkl", "user")
    second = DevicePrincipal("dev_mnopqrstuvwx", "user")

    await manager.update_personal_config(first, {
        "mcp_servers": {
            "private": {
                "command": "sh",
                "args": ["-c", "exit 0"],
                "cwd": "/administrator/mcp",
                "env": {"HOME": "/administrator", "PRIVATE_KEY": "first-only"},
            }
        }
    })
    first_config = manager._runtime_config(first)
    second_config = manager._runtime_config(second)

    assert manager.workspace_path(first) != manager.workspace_path(second)
    assert manager.workspace_path(first).parent.stat().st_mode & 0o777 == 0o700
    assert first_config.agents.defaults.workspace != second_config.agents.defaults.workspace
    assert first_config.tools.browser.user_data_dir != second_config.tools.browser.user_data_dir
    assert first_config.tools.web.proxy is None
    assert first_config.tools.exec.path_prepend == ""
    assert first_config.tools.webui_allow_local_service_access is False
    server = first_config.tools.mcp_servers["private"]
    assert server.cwd.startswith(str(tmp_path / "devices" / first.id))
    assert server.env["HOME"].startswith(str(tmp_path / "devices" / first.id))
    assert server.env["PRIVATE_KEY"] == "first-only"
    assert second_config.tools.mcp_servers == {}


@pytest.mark.asyncio
async def test_invalid_personal_cron_target_is_rejected_before_runtime_start(
    tmp_path,
) -> None:
    manager = DeviceRuntimeManager(
        config=Config(),
        outbound_bus=MessageBus(),
        legacy_sessions=object(),
        legacy_cron=object(),
        data_root=tmp_path / "devices",
    )
    principal = DevicePrincipal("dev_abcdefghijkl", "user")
    callback = manager._cron_callback(principal)
    job = SimpleNamespace(
        id="bad-target",
        payload=SimpleNamespace(to="legacy-chat", message="never run"),
    )

    assert await callback(job) is None
    assert manager.active_runtime_count == 0


def test_device_runtime_rejects_noncanonical_principal_paths(tmp_path) -> None:
    manager = DeviceRuntimeManager(
        config=Config(),
        outbound_bus=MessageBus(),
        legacy_sessions=object(),
        legacy_cron=object(),
        data_root=tmp_path / "devices",
    )

    with pytest.raises(ValueError, match="invalid device principal"):
        manager.workspace_path(DevicePrincipal("dev_../administrator", "user"))


@pytest.mark.asyncio
async def test_personal_message_tool_cannot_cross_chat_or_channel() -> None:
    sent: list[OutboundMessage] = []

    async def send(message: OutboundMessage) -> None:
        sent.append(message)

    tool = MessageTool(send_callback=send, current_conversation_only=True)
    tool.set_context(RequestContext(
        channel="websocket",
        chat_id="dev_abcdefghijkl:current",
    ))

    cross_channel = await tool.execute(
        content="not allowed",
        channel="feishu",
        chat_id="ou_someone_else",
    )
    cross_chat = await tool.execute(
        content="not allowed",
        channel="websocket",
        chat_id="dev_mnopqrstuvwx:other",
    )
    current = await tool.execute(content="allowed")

    assert "may only send" in cross_channel
    assert "may only send" in cross_chat
    assert current == "Message sent to websocket:dev_abcdefghijkl:current"
    assert [(message.channel, message.chat_id) for message in sent] == [
        ("websocket", "dev_abcdefghijkl:current")
    ]
