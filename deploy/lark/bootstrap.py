from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

INSTANCE_DIR = Path(__file__).resolve().parent
REPO_ROOT = INSTANCE_DIR.parents[1]
CONFIG_PATH = INSTANCE_DIR / "config.json"
WORKSPACE_PATH = INSTANCE_DIR / "workspace"


def ensure_repo_on_path() -> None:
    repo = str(REPO_ROOT)
    if repo not in sys.path:
        sys.path.insert(0, repo)


def ensure_config() -> None:
    if CONFIG_PATH.exists():
        return

    config = {
        "schemaVersion": 2,
        "providers": {
            "deepseek": {
                "apiKey": "${DEEPSEEK_API_KEY}",
                "apiBase": "https://api.deepseek.com",
            }
        },
        "modelPresets": {
            "primary": {
                "label": "DeepSeek Chat",
                "provider": "deepseek",
                "model": "deepseek-chat",
                "maxTokens": 8192,
                "contextWindowTokens": 65536,
                "temperature": 0.1,
            }
        },
        "agents": {
            "defaults": {
                "modelPreset": "primary",
                "workspace": str(WORKSPACE_PATH),
            }
        },
        "channels": {
            "websocket": {"enabled": True, "host": "127.0.0.1", "port": 8765},
            "feishu": {"enabled": False},
        },
        "tools": {
            "restrictToWorkspace": True,
            "cliApps": {
                "enable": True,
                "installTimeout": 300,
                "runTimeout": 120,
                "catalogTtlSeconds": 3600,
            },
        },
    }

    CONFIG_PATH.write_text(
        json.dumps(config, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def register_lark_cli() -> None:
    ensure_repo_on_path()

    from nanobot.apps.cli.service import CliAppManager
    from nanobot.config.loader import set_config_path

    wrapper_entry_point = INSTANCE_DIR / "lark-cli-nanobot"
    entry_point = str(wrapper_entry_point) if wrapper_entry_point.exists() else shutil.which("lark-cli")
    if not entry_point:
        raise SystemExit(
            "lark-cli 未安装或不在 PATH 中。请先确保 `lark-cli` 可执行后再运行 bootstrap。"
        )

    set_config_path(CONFIG_PATH)
    manager = CliAppManager(workspace=WORKSPACE_PATH)
    app = {
        "name": "feishu",
        "display_name": "Feishu/Lark CLI",
        "version": "local",
        "description": "Official Lark CLI bridged into nanobot CLI Apps.",
        "category": "communication",
        "package_manager": "npm",
        "npm_package": "@larksuite/cli",
        "entry_point": entry_point,
        "_source": "local",
    }

    manager._record_installed(app)


def main() -> None:
    WORKSPACE_PATH.mkdir(parents=True, exist_ok=True)
    ensure_config()
    register_lark_cli()
    print(f"Config ready: {CONFIG_PATH}")
    print(f"Workspace ready: {WORKSPACE_PATH}")
    print("CLI app registered: feishu -> lark-cli")


if __name__ == "__main__":
    main()
