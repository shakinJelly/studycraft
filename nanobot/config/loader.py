"""Configuration loading utilities."""

import json
import os
import re
import shutil
from contextlib import suppress
from pathlib import Path
from typing import Any

import pydantic
from pydantic import BaseModel

from nanobot.config.schema import Config, _resolve_tool_config_refs

# Global variable to store current config path (for multi-instance support)
_current_config_path: Path | None = None
_schema_refs_ready = False
CONFIG_SCHEMA_VERSION = 2
_MIGRATION_BACKUP_SUFFIX = ".pre-webui-feishu-v1.bak"


def set_config_path(path: Path) -> None:
    """Set the current config path (used to derive data directory)."""
    global _current_config_path
    _current_config_path = path


def get_config_path() -> Path:
    """Get the configuration file path."""
    if _current_config_path:
        return _current_config_path
    return Path.home() / ".nanobot" / "config.json"


def load_config(config_path: Path | None = None) -> Config:
    """
    Load configuration from file or create default.

    Args:
        config_path: Optional path to config file. Uses default if not provided.

    Returns:
        Loaded configuration object.
    """
    global _schema_refs_ready
    if not _schema_refs_ready:
        _resolve_tool_config_refs()
        _schema_refs_ready = True

    path = config_path or get_config_path()

    config = Config()
    if path.exists():
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            needs_persist = data.get("schemaVersion", data.get("schema_version")) != CONFIG_SCHEMA_VERSION
            if needs_persist:
                data = _migrate_config(data)
            config = Config.model_validate(data)
            if needs_persist:
                _persist_migrated_config(path, config)
        except (json.JSONDecodeError, ValueError, pydantic.ValidationError) as e:
            raise ValueError(f"Failed to load config from {path}: {e}") from e

    _apply_ssrf_whitelist(config)
    return config


def _apply_ssrf_whitelist(config: Config) -> None:
    """Apply SSRF whitelist from config to the network security module."""
    from nanobot.security.network import configure_ssrf_whitelist

    configure_ssrf_whitelist(config.tools.ssrf_whitelist)


def save_config(config: Config, config_path: Path | None = None) -> None:
    """
    Save configuration to file.

    Args:
        config: Configuration to save.
        config_path: Optional path to save to. Uses default if not provided.
    """
    path = config_path or get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    data = config.model_dump(mode="json", by_alias=True)

    _atomic_write_json(path, data)


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    temp_path = path.with_name(f".{path.name}.tmp")
    fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp_path, path)


def _persist_migrated_config(path: Path, config: Config) -> None:
    """Back up an old config once, then atomically persist the trimmed schema."""
    backup = path.with_name(path.name + _MIGRATION_BACKUP_SUFFIX)
    if not backup.exists():
        shutil.copyfile(path, backup)
        with suppress(OSError):
            backup.chmod(0o600)
    _atomic_write_json(path, config.model_dump(mode="json", by_alias=True))


_ENV_REF_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def resolve_config_env_vars(config: Config) -> Config:
    """Return *config* with ``${VAR}`` env-var references resolved.

    Walks in place so fields declared with ``exclude=True`` survive;
    returns the same instance when no references are present.
    Raises ``ValueError`` if a referenced variable is not set.
    """
    return _resolve_in_place(config)


def _resolve_in_place(obj: Any) -> Any:
    if isinstance(obj, str):
        new = _ENV_REF_PATTERN.sub(_env_replace, obj)
        return new if new != obj else obj
    if isinstance(obj, BaseModel):
        updates: dict[str, Any] = {}
        for name in type(obj).model_fields:
            old = getattr(obj, name)
            new = _resolve_in_place(old)
            if new is not old:
                updates[name] = new
        extras = obj.__pydantic_extra__
        new_extras: dict[str, Any] | None = None
        if extras:
            resolved = {k: _resolve_in_place(v) for k, v in extras.items()}
            if any(resolved[k] is not extras[k] for k in extras):
                new_extras = resolved
        if not updates and new_extras is None:
            return obj
        copy = obj.model_copy(update=updates) if updates else obj.model_copy()
        if new_extras is not None:
            copy.__pydantic_extra__ = new_extras
        return copy
    if isinstance(obj, dict):
        resolved = {k: _resolve_in_place(v) for k, v in obj.items()}
        return resolved if any(resolved[k] is not obj[k] for k in obj) else obj
    if isinstance(obj, list):
        resolved = [_resolve_in_place(v) for v in obj]
        return resolved if any(nv is not ov for nv, ov in zip(resolved, obj)) else obj
    return obj


def _resolve_env_vars(obj: object) -> object:
    """Recursively resolve ``${VAR}`` patterns in plain strings/dicts/lists."""
    if isinstance(obj, str):
        return _ENV_REF_PATTERN.sub(_env_replace, obj)
    if isinstance(obj, dict):
        return {k: _resolve_env_vars(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_resolve_env_vars(v) for v in obj]
    return obj


def _env_replace(match: re.Match[str]) -> str:
    name = match.group(1)
    value = os.environ.get(name)
    if value is None:
        raise ValueError(
            f"Environment variable '{name}' referenced in config is not set"
        )
    return value


def _migrate_config(data: dict) -> dict:
    """Migrate old config formats to current."""
    # Move tools.exec.restrictToWorkspace → tools.restrictToWorkspace
    data["schemaVersion"] = CONFIG_SCHEMA_VERSION

    providers = data.get("providers")
    deepseek = providers.get("deepseek", {}) if isinstance(providers, dict) else {}
    data["providers"] = {"deepseek": deepseek if isinstance(deepseek, dict) else {}}

    channels = data.get("channels")
    if not isinstance(channels, dict):
        channels = {}
    global_channel_keys = {
        "sendProgress", "send_progress",
        "sendToolHints", "send_tool_hints",
        "showReasoning", "show_reasoning",
        "extractDocumentText", "extract_document_text",
        "sendMaxRetries", "send_max_retries",
    }
    trimmed_channels = {key: value for key, value in channels.items() if key in global_channel_keys}
    websocket = channels.get("websocket")
    trimmed_channels["websocket"] = dict(websocket) if isinstance(websocket, dict) else {}
    trimmed_channels["websocket"]["enabled"] = True
    feishu = channels.get("feishu")
    trimmed_channels["feishu"] = dict(feishu) if isinstance(feishu, dict) else {"enabled": False}
    data["channels"] = trimmed_channels

    data.pop("api", None)
    data.pop("transcription", None)

    tools = data.get("tools", {})
    if not isinstance(tools, dict):
        tools = {}
        data["tools"] = tools
    tools.pop("imageGeneration", None)
    tools.pop("image_generation", None)
    exec_cfg = tools.get("exec", {})
    if "restrictToWorkspace" in exec_cfg and "restrictToWorkspace" not in tools:
        tools["restrictToWorkspace"] = exec_cfg.pop("restrictToWorkspace")

    # Move tools.myEnabled / tools.mySet → tools.my.{enable, allowSet}.
    # The old flat keys shipped in the initial MyTool landing; wrapping them in a
    # sub-config keeps `web` / `exec` / `my` symmetric and gives room to grow.
    if "myEnabled" in tools or "mySet" in tools:
        my_cfg = tools.setdefault("my", {})
        if "myEnabled" in tools and "enable" not in my_cfg:
            my_cfg["enable"] = tools.pop("myEnabled")
        else:
            tools.pop("myEnabled", None)
        if "mySet" in tools and "allowSet" not in my_cfg:
            my_cfg["allowSet"] = tools.pop("mySet")
        else:
            tools.pop("mySet", None)

    agents = data.setdefault("agents", {})
    defaults = agents.setdefault("defaults", {}) if isinstance(agents, dict) else {}
    if not isinstance(defaults, dict):
        defaults = {}
        agents["defaults"] = defaults
    presets_key = "modelPresets" if "modelPresets" in data else "model_presets"
    raw_presets = data.get(presets_key)
    raw_presets = raw_presets if isinstance(raw_presets, dict) else {}
    active_name = defaults.get("modelPreset", defaults.get("model_preset"))
    active = raw_presets.get(active_name, {}) if isinstance(active_name, str) else {}

    def _deepseek_preset(value: object) -> bool:
        if not isinstance(value, dict):
            return False
        provider = str(value.get("provider", "")).replace("-", "_").lower()
        model = str(value.get("model", "")).lower()
        return provider == "deepseek" or "deepseek" in model

    presets: dict[str, dict[str, Any]] = {
        str(name): {**value, "provider": "deepseek"}
        for name, value in raw_presets.items()
        if _deepseek_preset(value)
    }
    if not isinstance(active_name, str) or active_name not in presets:
        tuning_source = active if isinstance(active, dict) and active else defaults
        primary: dict[str, Any] = {
            "label": "DeepSeek Chat",
            "provider": "deepseek",
            "model": "deepseek-chat",
        }
        for camel, snake in (
            ("maxTokens", "max_tokens"),
            ("contextWindowTokens", "context_window_tokens"),
            ("temperature", "temperature"),
            ("reasoningEffort", "reasoning_effort"),
        ):
            if camel in tuning_source:
                primary[camel] = tuning_source[camel]
            elif snake in tuning_source:
                primary[camel] = tuning_source[snake]
        presets["primary"] = primary
        active_name = "primary"

    data["modelPresets"] = presets
    data.pop("model_presets", None)
    defaults["modelPreset"] = active_name
    defaults.pop("model_preset", None)
    defaults["provider"] = "deepseek"
    defaults["model"] = presets[active_name].get("model", "deepseek-chat")
    defaults.pop("fallbackModels", None)
    defaults.pop("fallback_models", None)
    return data
