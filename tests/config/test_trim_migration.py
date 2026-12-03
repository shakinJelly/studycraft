import json
import stat
from pathlib import Path

from nanobot.config.loader import CONFIG_SCHEMA_VERSION, load_config, save_config
from nanobot.config.schema import Config


def _write_old_config(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "agents": {
                    "defaults": {
                        "workspace": "/tmp/learning-workspace",
                        "model": "anthropic/claude-sonnet",
                        "provider": "anthropic",
                        "maxTokens": 4096,
                        "contextWindowTokens": 262144,
                        "temperature": 0.3,
                    }
                },
                "providers": {
                    "anthropic": {"apiKey": "anthropic-secret"},
                    "deepseek": {"apiKey": "deepseek-secret"},
                    "openai": {"apiKey": "openai-secret"},
                },
                "channels": {
                    "telegram": {"enabled": True, "token": "telegram-secret"},
                    "websocket": {"enabled": False, "port": 9000},
                    "feishu": {"enabled": True, "appId": "cli-test"},
                },
                "transcription": {"enabled": True},
                "api": {"enabled": True},
                "tools": {
                    "restrictToWorkspace": True,
                    "imageGeneration": {"enabled": True},
                },
            }
        ),
        encoding="utf-8",
    )


def test_old_config_is_trimmed_and_backed_up_once(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    _write_old_config(path)

    migrated = load_config(path)
    backup = path.with_name(path.name + ".pre-webui-feishu-v1.bak")
    first_backup = backup.read_bytes()

    assert migrated.schema_version == CONFIG_SCHEMA_VERSION
    assert migrated.providers.deepseek.api_key == "deepseek-secret"
    assert migrated.channels.websocket["enabled"] is True
    assert migrated.channels.websocket["port"] == 9000
    assert migrated.channels.feishu["enabled"] is True
    assert migrated.tools.restrict_to_workspace is True
    assert migrated.agents.defaults.workspace == "/tmp/learning-workspace"
    assert migrated.agents.defaults.model_preset == "primary"
    assert migrated.model_presets["primary"].model == "deepseek-chat"
    assert migrated.model_presets["primary"].max_tokens == 4096
    assert migrated.model_presets["primary"].context_window_tokens == 262144
    assert migrated.model_presets["primary"].temperature == 0.3

    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert set(persisted["providers"]) == {"deepseek"}
    assert {"websocket", "feishu"}.issubset(persisted["channels"])
    assert "telegram" not in persisted["channels"]
    assert "transcription" not in persisted
    assert "api" not in persisted
    assert "imageGeneration" not in persisted["tools"]

    load_config(path)
    assert backup.read_bytes() == first_backup


def test_existing_deepseek_presets_are_preserved(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "agents": {"defaults": {"modelPreset": "reasoner"}},
                "modelPresets": {
                    "reasoner": {
                        "provider": "deepseek",
                        "model": "deepseek-reasoner",
                        "temperature": 0.0,
                    },
                    "claude": {"provider": "anthropic", "model": "claude-sonnet"},
                },
            }
        ),
        encoding="utf-8",
    )

    migrated = load_config(path)

    assert set(migrated.model_presets) == {"reasoner"}
    assert migrated.agents.defaults.model_preset == "reasoner"
    assert migrated.agents.defaults.model == "deepseek-reasoner"


def test_saved_config_is_private_even_when_replacing_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("{}", encoding="utf-8")
    path.chmod(0o644)

    save_config(Config(), path)

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
