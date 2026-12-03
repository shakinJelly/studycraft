import os
from pathlib import Path

import pytest

from nanobot.config.loader import load_config, save_config
from nanobot.config.schema import Config
from nanobot.webui.settings_api import (
    WebUISettingsError,
    create_model_configuration,
    settings_payload,
    update_feishu_integration,
    update_github_integration,
    update_provider_settings,
)


@pytest.fixture
def config_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "config.json"
    save_config(Config(), path)
    monkeypatch.setattr("nanobot.config.loader._current_config_path", path)
    return path


def test_settings_payload_only_exposes_deepseek(config_path: Path) -> None:
    payload = settings_payload()

    assert [provider["name"] for provider in payload["providers"]] == ["deepseek"]
    assert payload["agent"]["model"] == "deepseek-chat"
    assert payload["agent"]["has_api_key"] is False
    assert "transcription" not in payload
    assert "image_generation" not in payload
    assert payload["surface"] == "browser"


def test_saving_deepseek_key_makes_chat_ready(config_path: Path) -> None:
    payload = update_provider_settings(
        {"provider": ["deepseek"], "api_key": ["sk-deepseek-test"]}
    )

    assert payload["agent"]["has_api_key"] is True
    assert load_config(config_path).providers.deepseek.api_key == "sk-deepseek-test"


def test_unknown_provider_is_rejected(config_path: Path) -> None:
    with pytest.raises(WebUISettingsError, match="unknown provider"):
        update_provider_settings({"provider": ["openai"], "api_key": ["sk-test"]})


def test_model_configuration_is_always_deepseek(config_path: Path) -> None:
    config = load_config(config_path)
    config.providers.deepseek.api_key = "sk-test"
    save_config(config, config_path)

    payload = create_model_configuration(
        {"label": ["Reasoner"], "provider": ["deepseek"], "model": ["deepseek-reasoner"]}
    )

    assert payload["agent"]["model"] == "deepseek-reasoner"
    assert load_config(config_path).model_presets["reasoner"].provider == "deepseek"


def test_feishu_integration_reads_and_updates_builtin_channel_field(config_path: Path) -> None:
    config = load_config(config_path)
    config.channels.feishu = {
        "enabled": True,
        "appId": "cli_test_app",
        "appSecret": "test-secret",
        "domain": "feishu",
    }
    save_config(config, config_path)

    payload = settings_payload()
    assert payload["integrations"]["feishu"] == {
        "configured": True,
        "enabled": True,
        "app_id_hint": "cli_••••_app",
        "domain": "feishu",
    }

    update_feishu_integration({"domain": ["lark"]})

    saved = load_config(config_path).channels.feishu
    assert saved["domain"] == "lark"
    assert saved["appId"] == "cli_test_app"
    assert saved["appSecret"] == "test-secret"


def test_github_token_hot_reloads_without_gateway_restart(
    config_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    payload = update_github_integration({"token": ["new-token"]})

    assert payload["requires_restart"] is False
    assert load_config(config_path).tools.integrations.github.token == "new-token"
    assert os.environ["GH_TOKEN"] == "new-token"


def test_github_token_hot_reload_replaces_and_disconnects_config_token(
    config_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load_config(config_path)
    config.tools.integrations.github.token = "old-token"
    save_config(config, config_path)
    monkeypatch.setenv("GH_TOKEN", "old-token")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    update_github_integration({"token": ["new-token"]})
    assert os.environ["GH_TOKEN"] == "new-token"

    update_github_integration({"token": [""]})
    assert "GH_TOKEN" not in os.environ


def test_github_token_hot_reload_preserves_host_token(
    config_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setenv("GITHUB_TOKEN", "host-token")

    update_github_integration({"token": ["settings-token"]})

    assert "GH_TOKEN" not in os.environ
    assert os.environ["GITHUB_TOKEN"] == "host-token"
