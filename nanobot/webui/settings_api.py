"""Settings REST helpers for the WebUI HTTP surface.

The WebSocket channel owns transport/authentication. This module owns the
settings payload shape and the allowlisted config mutations exposed to WebUI.
"""

from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx

from nanobot import __version__
from nanobot.config.loader import get_config_path, load_config, save_config
from nanobot.config.schema import ModelPresetConfig
from nanobot.providers.registry import PROVIDERS, find_by_name
from nanobot.security.workspace_access import workspace_sandbox_status
from nanobot.webui.token_usage import token_usage_payload
from nanobot.webui.workspaces import (
    read_webui_default_access_mode,
    write_webui_default_access_mode,
)

QueryParams = dict[str, list[str]]
RuntimeSurface = Literal["browser"]


def _version_payload() -> dict[str, Any]:
    """Return version info for the settings payload."""
    return {
        "current": __version__,
    }

_RUNTIME_CAPABILITIES = {
    "can_restart_engine": False,
    "can_pick_folder": False,
    "can_open_logs": False,
    "can_export_diagnostics": False,
}

_BROWSER_RESTART_BEHAVIOR_BY_SECTION = {
    "appearance": "none",
    "models": "none",
    "providers": "none",
    "runtime": "engineRestart",
    "browser": "engineRestart",
    "apps": "engineRestart",
    "advanced": "appRestart",
}

_WEB_SEARCH_PROVIDER_OPTIONS: tuple[dict[str, str], ...] = (
    {"name": "duckduckgo", "label": "DuckDuckGo", "credential": "none"},
    {"name": "brave", "label": "Brave Search", "credential": "api_key"},
    {"name": "tavily", "label": "Tavily", "credential": "api_key"},
    {"name": "searxng", "label": "SearXNG", "credential": "base_url"},
    {"name": "jina", "label": "Jina", "credential": "api_key"},
    {"name": "kagi", "label": "Kagi", "credential": "api_key"},
    {"name": "exa", "label": "Exa", "credential": "api_key"},
    {"name": "olostep", "label": "Olostep", "credential": "api_key"},
    {"name": "bocha", "label": "Bocha", "credential": "api_key"},
    {"name": "volcengine", "label": "Volcengine Search", "credential": "api_key"},
)
_WEB_SEARCH_PROVIDER_BY_NAME = {
    provider["name"]: provider for provider in _WEB_SEARCH_PROVIDER_OPTIONS
}

_CONTEXT_WINDOW_TOKEN_OPTIONS = {65_536, 262_144}
_MODEL_CONFIGURATION_SLUG_RE = re.compile(r"[^a-z0-9_-]+")
_ENV_REF_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

_MODEL_LIST_UNSUPPORTED_BACKENDS: set[str] = set()
_MODEL_LIST_CATALOG_PROVIDERS: set[str] = set()
_MODEL_LIST_OFFICIAL_PROVIDERS = {"deepseek"}


class WebUISettingsError(ValueError):
    """User-facing settings validation failure."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _normalize_surface(surface: str | None) -> RuntimeSurface:
    return "browser"


def runtime_capabilities(
    surface: str | None = "browser",
    overrides: dict[str, Any] | None = None,
) -> dict[str, bool]:
    """Return the capability flags exposed to the WebUI runtime."""
    result = dict(_RUNTIME_CAPABILITIES)
    for key, value in (overrides or {}).items():
        if key in result:
            result[key] = bool(value)
    return result


def restart_behavior_by_section(surface: str | None = "browser") -> dict[str, str]:
    return dict(_BROWSER_RESTART_BEHAVIOR_BY_SECTION)


def decorate_settings_payload(
    payload: dict[str, Any],
    *,
    surface: str | None = "browser",
    runtime_capability_overrides: dict[str, Any] | None = None,
    restart_required_sections: list[str] | None = None,
    apply_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Attach runtime-surface metadata without changing the core settings shape."""
    surface_value = _normalize_surface(surface)
    sections = restart_required_sections
    if sections is None:
        raw_sections = payload.get("restart_required_sections") or []
        sections = [str(section) for section in raw_sections if isinstance(section, str)]
    sections = sorted(dict.fromkeys(sections))
    result = dict(payload)
    result["surface"] = surface_value
    result["runtime_surface"] = surface_value
    result["runtime_capabilities"] = runtime_capabilities(
        surface_value,
        runtime_capability_overrides,
    )
    result["restart_behavior_by_section"] = restart_behavior_by_section(surface_value)
    result["restart_required_sections"] = sections
    if sections:
        result["requires_restart"] = True
    else:
        result["requires_restart"] = bool(result.get("requires_restart", False))
    result["apply_state"] = apply_state or {
        "status": "pending" if result["requires_restart"] else "idle",
        "sections": sections,
    }
    return result


def _query_first(query: QueryParams, key: str) -> str | None:
    values = query.get(key)
    return values[0] if values else None


def _query_first_alias(query: QueryParams, snake: str, camel: str) -> str | None:
    value = _query_first(query, snake)
    return _query_first(query, camel) if value is None else value


def _mask_secret_hint(secret: str | None) -> str | None:
    if not secret:
        return None
    if len(secret) <= 8:
        return "••••"
    return f"{secret[:4]}••••{secret[-4:]}"


def _feishu_channel_config(config: Any) -> dict[str, Any]:
    """Return the raw Feishu channel config, including the built-in schema field."""
    raw = getattr(config.channels, "feishu", None)
    if isinstance(raw, dict):
        return dict(raw)
    extra = getattr(config.channels, "model_extra", None) or {}
    raw = extra.get("feishu")
    return dict(raw) if isinstance(raw, dict) else {}


def _integrations_payload(config: Any) -> dict[str, Any]:
    """Build the integrations settings slice with masked secrets only."""
    integrations = config.tools.integrations
    canvas = integrations.canvas
    github = integrations.github
    piazza = integrations.piazza
    feishu = _feishu_channel_config(config)
    feishu_app_id = str(feishu.get("appId") or feishu.get("app_id") or "")
    feishu_app_secret = str(feishu.get("appSecret") or feishu.get("app_secret") or "")
    gh_env = bool(os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"))
    return {
        "canvas": {
            "configured": bool(canvas.token) or bool(os.environ.get("CANVAS_ACCESS_TOKEN")),
            "token_hint": _mask_secret_hint(canvas.token),
            "base_url": canvas.base_url or None,
            "env_fallback": bool(os.environ.get("CANVAS_ACCESS_TOKEN")),
        },
        "github": {
            "configured": bool(github.token) or gh_env,
            "token_hint": _mask_secret_hint(github.token),
            "gh_cli_available": bool(shutil.which("gh")),
            "env_fallback": gh_env,
        },
        "piazza": {
            "configured": bool(piazza.session_cookie) or bool(os.environ.get("PIAZZA_SESSION_COOKIE")),
            "cookie_hint": _mask_secret_hint(piazza.session_cookie),
            "env_fallback": bool(os.environ.get("PIAZZA_SESSION_COOKIE")),
        },
        "feishu": {
            "configured": bool(feishu_app_id and feishu_app_secret),
            "enabled": bool(feishu.get("enabled")),
            "app_id_hint": _mask_secret_hint(feishu_app_id),
            "domain": str(feishu.get("domain") or "feishu"),
        },
        "discourse_sites": [
            {
                "name": site.name,
                "base_url": site.base_url,
                "configured": bool(site.session_cookie),
                "cookie_hint": _mask_secret_hint(site.session_cookie),
            }
            for site in integrations.discourse_sites
        ],
        "custom_sites": [
            {
                "name": site.name,
                "base_url": site.base_url,
                "auth_kind": site.auth_kind,
                "auth_value_hint": _mask_secret_hint(site.auth_value),
            }
            for site in integrations.custom_sites
        ],
    }


def _resolve_env_placeholders(value: str | None) -> str | None:
    if not value:
        return None
    missing = False

    def replace(match: re.Match[str]) -> str:
        nonlocal missing
        env_value = os.environ.get(match.group(1))
        if env_value is None:
            missing = True
            return ""
        return env_value

    resolved = _ENV_REF_RE.sub(replace, value).strip()
    if missing and not resolved:
        return None
    return resolved or None


def _provider_requires_api_key(spec: Any) -> bool:
    return spec.name == "deepseek"


def _provider_configured_for_settings(spec: Any, provider_config: Any) -> bool:
    return spec.name == "deepseek" and bool(provider_config.api_key)


def _model_catalog_kind(spec: Any) -> str:
    if spec.name in _MODEL_LIST_CATALOG_PROVIDERS:
        return "catalog"
    if spec.name in _MODEL_LIST_OFFICIAL_PROVIDERS:
        return "official"
    if spec.is_local:
        return "local"
    if spec.is_direct:
        return "custom"
    if spec.is_gateway:
        return "catalog"
    return "official"


def _model_id_from_row(row: Any) -> str | None:
    if isinstance(row, str):
        return row.strip() or None
    if not isinstance(row, dict):
        return None
    for key in ("id", "name", "model"):
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _model_context_window(row: Any) -> int | None:
    if not isinstance(row, dict):
        return None
    for key in (
        "context_window",
        "context_length",
        "max_context_length",
        "max_model_len",
        "max_input_tokens",
    ):
        value = row.get(key)
        if isinstance(value, int) and value > 0:
            return value
        if isinstance(value, float) and value > 0:
            return int(value)
    return None


def _model_row_payload(row: Any) -> dict[str, Any] | None:
    model_id = _model_id_from_row(row)
    if not model_id:
        return None
    label: str | None = None
    owned_by: str | None = None
    if isinstance(row, dict):
        raw_label = row.get("display_name") or row.get("label") or row.get("name")
        if isinstance(raw_label, str) and raw_label.strip() and raw_label.strip() != model_id:
            label = raw_label.strip()
        raw_owner = row.get("owned_by") or row.get("owner") or row.get("organization")
        if isinstance(raw_owner, str) and raw_owner.strip():
            owned_by = raw_owner.strip()
    return {
        "id": model_id,
        "label": label,
        "owned_by": owned_by,
        "context_window": _model_context_window(row),
    }


def _extract_model_rows(body: Any) -> list[dict[str, Any]]:
    raw_rows = body.get("data") if isinstance(body, dict) else body
    if not isinstance(raw_rows, list):
        return []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_row in raw_rows:
        row = _model_row_payload(raw_row)
        if row is None or row["id"] in seen:
            continue
        seen.add(row["id"])
        rows.append(row)
    return rows


def provider_models_payload(query: QueryParams) -> dict[str, Any]:
    """Fetch an OpenAI-compatible provider's model list for Settings.

    The result is advisory only: users can always type a custom model id. This
    helper deliberately avoids mutating config so probing model lists never
    changes runtime behavior.
    """
    provider_name = (_query_first(query, "provider") or "").strip()
    if not provider_name:
        raise WebUISettingsError("provider is required")
    spec = find_by_name(provider_name)
    if spec is None:
        raise WebUISettingsError("unknown provider")

    base_payload: dict[str, Any] = {
        "provider": spec.name,
        "label": spec.label,
        "catalog_kind": _model_catalog_kind(spec),
        "models": [],
        "model_count": 0,
        "message": None,
        "fetched_at": time.time(),
    }
    config = load_config()
    provider_config = getattr(config.providers, spec.name, None)
    if provider_config is None:
        raise WebUISettingsError("unknown provider")

    api_base = _resolve_env_placeholders(provider_config.api_base) or spec.default_api_base
    if not api_base:
        return {
            **base_payload,
            "status": "missing_api_base",
            "message": "Configure an API base URL to load models.",
        }

    api_key = _resolve_env_placeholders(provider_config.api_key)
    if _provider_requires_api_key(spec) and not api_key:
        return {
            **base_payload,
            "status": "not_configured",
            "message": "Configure this provider before loading models.",
        }

    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    models_url = f"{api_base.rstrip('/')}/models"
    try:
        response = httpx.get(
            models_url,
            headers=headers,
            timeout=10.0,
            follow_redirects=False,
        )
        response.raise_for_status()
        rows = _extract_model_rows(response.json())
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status in {401, 403}:
            return {
                **base_payload,
                "status": "not_configured",
                "message": "The provider rejected the configured credential.",
            }
        return {
            **base_payload,
            "status": "error",
            "message": f"Model list request failed with HTTP {status}.",
        }
    except (httpx.HTTPError, ValueError) as exc:
        return {
            **base_payload,
            "status": "error",
            "message": f"Could not load models: {exc}",
        }

    return {
        **base_payload,
        "status": "available",
        "models": rows,
        "model_count": len(rows),
    }


def _parse_bool(value: str, field: str) -> bool:
    normalized = value.strip().lower()
    if normalized not in {"1", "0", "true", "false", "yes", "no"}:
        raise WebUISettingsError(f"{field} must be boolean")
    return normalized in {"1", "true", "yes"}


def _parse_context_window_tokens(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        parsed = int(value)
    except ValueError:
        raise WebUISettingsError("context_window_tokens must be an integer") from None
    if parsed not in _CONTEXT_WINDOW_TOKEN_OPTIONS:
        raise WebUISettingsError("context_window_tokens must be 65536 or 262144")
    return parsed


def _model_configuration_slug(label: str) -> str:
    normalized = _MODEL_CONFIGURATION_SLUG_RE.sub("-", label.strip().lower())
    normalized = normalized.strip("-_")
    if not normalized:
        raise WebUISettingsError("configuration name is required")
    if normalized == "default":
        raise WebUISettingsError("configuration name is reserved")
    if len(normalized) > 48:
        normalized = normalized[:48].rstrip("-_")
    return normalized


def _validate_configured_provider(config: Any, provider: str) -> None:
    spec = find_by_name(provider)
    if spec is None:
        raise WebUISettingsError("unknown provider")
    provider_config = getattr(config.providers, provider, None)
    if (
        provider_config is None
        or not _provider_configured_for_settings(spec, provider_config)
    ):
        raise WebUISettingsError("provider is not configured")


def settings_payload(
    *,
    requires_restart: bool = False,
    surface: str | None = "browser",
    runtime_capability_overrides: dict[str, Any] | None = None,
    restart_required_sections: list[str] | None = None,
    apply_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    config = load_config()
    defaults = config.agents.defaults
    active_preset_name = defaults.model_preset or "default"
    try:
        effective_preset = config.resolve_preset()
    except Exception:
        effective_preset = config.resolve_default_preset()
        active_preset_name = "default"

    provider_name = (
        config.get_provider_name(effective_preset.model, preset=effective_preset)
        or effective_preset.provider
    )
    provider = config.get_provider(effective_preset.model, preset=effective_preset)
    selected_provider = provider_name
    if effective_preset.provider != "auto":
        spec = find_by_name(effective_preset.provider)
        selected_provider = spec.name if spec else provider_name

    providers = []
    for spec in PROVIDERS:
        provider_config = getattr(config.providers, spec.name, None)
        if provider_config is None:
            continue
        row = {
            "name": spec.name,
            "label": spec.label,
            "configured": _provider_configured_for_settings(spec, provider_config),
            "auth_type": "api_key",
            "api_key_required": _provider_requires_api_key(spec),
            "api_key_hint": _mask_secret_hint(provider_config.api_key),
            "api_base": provider_config.api_base,
            "default_api_base": spec.default_api_base or None,
            "model_selectable": True,
        }
        providers.append(row)

    search_config = config.tools.web.search
    search_provider = (
        search_config.provider
        if search_config.provider in _WEB_SEARCH_PROVIDER_BY_NAME
        else "duckduckgo"
    )
    model_presets = [
        {
            "name": "default",
            "label": "Default",
            "active": active_preset_name == "default",
            "is_default": True,
            "model": defaults.model,
            "provider": defaults.provider,
            "max_tokens": defaults.max_tokens,
            "context_window_tokens": defaults.context_window_tokens,
            "temperature": defaults.temperature,
            "reasoning_effort": defaults.reasoning_effort,
        }
    ]
    for name, preset in config.model_presets.items():
        model_presets.append(
            {
                "name": name,
                "label": preset.label or name,
                "active": active_preset_name == name,
                "is_default": False,
                "model": preset.model,
                "provider": preset.provider,
                "max_tokens": preset.max_tokens,
                "context_window_tokens": preset.context_window_tokens,
                "temperature": preset.temperature,
                "reasoning_effort": preset.reasoning_effort,
            }
        )

    exec_config = config.tools.exec
    sandbox_status = workspace_sandbox_status(
        restrict_to_workspace=config.tools.restrict_to_workspace,
        workspace=config.workspace_path,
    )
    payload = {
        "agent": {
            "model": effective_preset.model,
            "provider": selected_provider,
            "resolved_provider": provider_name,
            "has_api_key": bool(provider and provider.api_key),
            "model_preset": active_preset_name,
            "max_tokens": effective_preset.max_tokens,
            "context_window_tokens": effective_preset.context_window_tokens,
            "temperature": effective_preset.temperature,
            "reasoning_effort": effective_preset.reasoning_effort,
            "timezone": defaults.timezone,
            "bot_name": defaults.bot_name,
            "bot_icon": defaults.bot_icon,
            "tool_hint_max_length": defaults.tool_hint_max_length,
        },
        "model_presets": model_presets,
        "providers": providers,
        "web_search": {
            "provider": search_provider,
            "api_key_hint": _mask_secret_hint(search_config.api_key),
            "base_url": search_config.base_url or None,
            "max_results": search_config.max_results,
            "timeout": search_config.timeout,
            "providers": list(_WEB_SEARCH_PROVIDER_OPTIONS),
        },
        "web": {
            "enable": config.tools.web.enable,
            "proxy": config.tools.web.proxy,
            "user_agent": config.tools.web.user_agent,
            "search": {
                "max_results": search_config.max_results,
                "timeout": search_config.timeout,
            },
            "fetch": {
                "use_jina_reader": config.tools.web.fetch.use_jina_reader,
            },
        },
        "runtime": {
            "config_path": str(get_config_path().expanduser()),
            "workspace_path": str(config.workspace_path),
            "gateway_host": config.gateway.host,
            "gateway_port": config.gateway.port,
            "heartbeat": {
                "enabled": config.gateway.heartbeat.enabled,
                "interval_s": config.gateway.heartbeat.interval_s,
                "keep_recent_messages": config.gateway.heartbeat.keep_recent_messages,
            },
            "dream": {
                "schedule": defaults.dream.describe_schedule(),
            },
            "unified_session": defaults.unified_session,
        },
        "usage": token_usage_payload(timezone_name=defaults.timezone),
        "advanced": {
            "restrict_to_workspace": config.tools.restrict_to_workspace,
            "workspace_sandbox": sandbox_status.as_dict(),
            "webui_allow_local_service_access": config.tools.webui_allow_local_service_access,
            "allow_local_preview_access": config.tools.webui_allow_local_service_access,
            "webui_default_access_mode": read_webui_default_access_mode(),
            "private_service_protection_enabled": True,
            "ssrf_whitelist_count": len(config.tools.ssrf_whitelist),
            "mcp_server_count": len(config.tools.mcp_servers),
            "exec_enabled": exec_config.enable,
            "exec_sandbox": exec_config.sandbox or None,
            "exec_path_prepend_set": bool(exec_config.path_prepend),
            "exec_path_append_set": bool(exec_config.path_append),
        },
        "integrations": _integrations_payload(config),
        "requires_restart": requires_restart,
        "version": _version_payload(),
    }
    return decorate_settings_payload(
        payload,
        surface=surface,
        runtime_capability_overrides=runtime_capability_overrides,
        restart_required_sections=restart_required_sections,
        apply_state=apply_state,
    )


def settings_usage_payload(*, state_path: Path | None = None) -> dict[str, Any]:
    """Return the lightweight token usage slice for Overview refreshes."""
    config = load_config()
    return token_usage_payload(
        timezone_name=config.agents.defaults.timezone,
        state_path=state_path,
    )


def update_agent_settings(query: QueryParams) -> dict[str, Any]:
    config = load_config()
    defaults = config.agents.defaults
    changed = False
    restart_required = False

    if "model_preset" in query or "modelPreset" in query:
        preset = (_query_first_alias(query, "model_preset", "modelPreset") or "").strip()
        preset_value = None if not preset or preset == "default" else preset
        if preset_value is not None and preset_value not in config.model_presets:
            raise WebUISettingsError("unknown model preset")
        if defaults.model_preset != preset_value:
            defaults.model_preset = preset_value
            changed = True

    model = _query_first(query, "model")
    if model is not None:
        model = model.strip()
        if not model:
            raise WebUISettingsError("model is required")
        if defaults.model != model:
            defaults.model = model
            changed = True

    provider = _query_first(query, "provider")
    if provider is not None:
        provider = provider.strip()
        if not provider:
            raise WebUISettingsError("provider is required")
        _validate_configured_provider(config, provider)
        if defaults.provider != provider:
            defaults.provider = provider
            changed = True

    reasoning_effort = _query_first_alias(query, "reasoning_effort", "reasoningEffort")
    if reasoning_effort is not None:
        reasoning_effort = reasoning_effort.strip().lower()
        allowed = {"", "none", "low", "medium", "high", "adaptive"}
        if reasoning_effort not in allowed:
            raise WebUISettingsError(
                "reasoning_effort must be one of none, low, medium, high, adaptive"
            )
        effort_value = None if reasoning_effort in {"", "none"} else reasoning_effort
        if defaults.reasoning_effort != effort_value:
            defaults.reasoning_effort = effort_value
            changed = True

    context_window_tokens = _parse_context_window_tokens(
        _query_first_alias(query, "context_window_tokens", "contextWindowTokens")
    )
    if (
        context_window_tokens is not None
        and defaults.context_window_tokens != context_window_tokens
    ):
        defaults.context_window_tokens = context_window_tokens
        changed = True

    timezone = _query_first(query, "timezone")
    if timezone is not None:
        timezone = timezone.strip()
        if not timezone:
            raise WebUISettingsError("timezone is required")
        try:
            ZoneInfo(timezone)
        except Exception:
            raise WebUISettingsError("invalid timezone") from None
        if defaults.timezone != timezone:
            defaults.timezone = timezone
            changed = True
            restart_required = True

    bot_name = _query_first_alias(query, "bot_name", "botName")
    if bot_name is not None:
        bot_name = bot_name.strip()
        if not bot_name:
            raise WebUISettingsError("bot_name is required")
        if defaults.bot_name != bot_name:
            defaults.bot_name = bot_name
            changed = True
            restart_required = True

    bot_icon = _query_first_alias(query, "bot_icon", "botIcon")
    if bot_icon is not None:
        bot_icon = bot_icon.strip()
        if defaults.bot_icon != bot_icon:
            defaults.bot_icon = bot_icon
            changed = True
            restart_required = True

    tool_hint_max_length = _query_first_alias(
        query,
        "tool_hint_max_length",
        "toolHintMaxLength",
    )
    if tool_hint_max_length is not None:
        try:
            parsed = int(tool_hint_max_length)
        except ValueError:
            raise WebUISettingsError("tool_hint_max_length must be an integer") from None
        if parsed < 20 or parsed > 500:
            raise WebUISettingsError("tool_hint_max_length must be between 20 and 500")
        if defaults.tool_hint_max_length != parsed:
            defaults.tool_hint_max_length = parsed
            changed = True
            restart_required = True

    if changed:
        save_config(config)
    return settings_payload(requires_restart=restart_required)


def create_model_configuration(query: QueryParams) -> dict[str, Any]:
    label = (_query_first_alias(query, "label", "displayName") or "").strip()
    raw_name = (_query_first(query, "name") or label).strip()
    model = (_query_first(query, "model") or "").strip()
    provider = (_query_first(query, "provider") or "").strip()

    if not label:
        label = raw_name
    if not model:
        raise WebUISettingsError("model is required")
    if not provider:
        raise WebUISettingsError("provider is required")

    name = _model_configuration_slug(raw_name or label)
    config = load_config()
    if name in config.model_presets:
        raise WebUISettingsError("configuration already exists", status=409)
    _validate_configured_provider(config, provider)

    base = config.resolve_default_preset()
    config.model_presets[name] = ModelPresetConfig(
        label=label,
        model=model,
        provider=provider,
        max_tokens=base.max_tokens,
        context_window_tokens=base.context_window_tokens,
        temperature=base.temperature,
        reasoning_effort=base.reasoning_effort,
    )
    config.agents.defaults.model_preset = name
    save_config(config)
    return settings_payload()


def update_model_configuration(query: QueryParams) -> dict[str, Any]:
    name = (_query_first(query, "name") or "").strip()
    if not name or name == "default":
        raise WebUISettingsError("model configuration is required")

    config = load_config()
    preset = config.model_presets.get(name)
    if preset is None:
        raise WebUISettingsError("unknown model configuration")

    changed = False
    label = _query_first_alias(query, "label", "displayName")
    if label is not None:
        label = label.strip()
        if not label:
            raise WebUISettingsError("label is required")
        if preset.label != label:
            preset.label = label
            changed = True

    model = _query_first(query, "model")
    if model is not None:
        model = model.strip()
        if not model:
            raise WebUISettingsError("model is required")
        if preset.model != model:
            preset.model = model
            changed = True

    provider = _query_first(query, "provider")
    if provider is not None:
        provider = provider.strip()
        if not provider:
            raise WebUISettingsError("provider is required")
        _validate_configured_provider(config, provider)
        if preset.provider != provider:
            preset.provider = provider
            changed = True

    context_window_tokens = _parse_context_window_tokens(
        _query_first_alias(query, "context_window_tokens", "contextWindowTokens")
    )
    if (
        context_window_tokens is not None
        and preset.context_window_tokens != context_window_tokens
    ):
        preset.context_window_tokens = context_window_tokens
        changed = True

    if config.agents.defaults.model_preset != name:
        config.agents.defaults.model_preset = name
        changed = True

    if changed:
        save_config(config)
    return settings_payload()


def update_provider_settings(query: QueryParams) -> dict[str, Any]:
    provider_name = (_query_first(query, "provider") or "").strip()
    if not provider_name:
        raise WebUISettingsError("provider is required")
    spec = find_by_name(provider_name)
    if spec is None:
        raise WebUISettingsError("unknown provider")

    config = load_config()
    provider_config = getattr(config.providers, spec.name, None)
    if provider_config is None:
        raise WebUISettingsError("unknown provider")

    changed = False
    if "api_key" in query or "apiKey" in query:
        api_key = _query_first_alias(query, "api_key", "apiKey")
        api_key = (api_key or "").strip() or None
        if provider_config.api_key != api_key:
            provider_config.api_key = api_key
            changed = True

    if "api_base" in query or "apiBase" in query:
        api_base = _query_first_alias(query, "api_base", "apiBase")
        api_base = (api_base or "").strip() or None
        if provider_config.api_base != api_base:
            provider_config.api_base = api_base
            changed = True

    if changed:
        save_config(config)
    return settings_payload()


# --- Integrations (Canvas / GitHub / Feishu / custom sites) -----------------

_CUSTOM_SITE_AUTH_KINDS = {"cookie", "bearer", "header"}


def update_canvas_integration(query: QueryParams) -> dict[str, Any]:
    config = load_config()
    canvas = config.tools.integrations.canvas
    changed = False
    if "token" in query or "accessToken" in query:
        token = (_query_first_alias(query, "token", "accessToken") or "").strip()
        if canvas.token != token:
            canvas.token = token
            changed = True
    if "base_url" in query or "baseUrl" in query:
        base_url = (_query_first_alias(query, "base_url", "baseUrl") or "").strip()
        if canvas.base_url != base_url:
            canvas.base_url = base_url
            changed = True
    if changed:
        save_config(config)
    # Toggling the token changes canvas tool enablement -> restart needed.
    return settings_payload(requires_restart=changed)


def update_github_integration(query: QueryParams) -> dict[str, Any]:
    config = load_config()
    github = config.tools.integrations.github
    previous_token = (github.token or "").strip()
    changed = False
    if "token" in query or "accessToken" in query:
        token = (_query_first_alias(query, "token", "accessToken") or "").strip()
        if github.token != token:
            github.token = token
            changed = True
    if changed:
        save_config(config)
        _update_github_runtime_token(previous_token, token)
    return settings_payload(requires_restart=False)


def _update_github_runtime_token(previous_token: str, token: str) -> None:
    """Hot-reload the config-managed token without replacing host credentials."""
    active = os.environ.get("GH_TOKEN")
    if previous_token and active == previous_token:
        if token:
            os.environ["GH_TOKEN"] = token
        else:
            os.environ.pop("GH_TOKEN", None)
        return
    if token and not active and not os.environ.get("GITHUB_TOKEN"):
        os.environ["GH_TOKEN"] = token


def update_piazza_integration(query: QueryParams) -> dict[str, Any]:
    config = load_config()
    piazza = config.tools.integrations.piazza
    changed = False
    if "session_cookie" in query or "sessionCookie" in query:
        cookie = (_query_first_alias(query, "session_cookie", "sessionCookie") or "").strip()
        if piazza.session_cookie != cookie:
            piazza.session_cookie = cookie
            changed = True
    if changed:
        save_config(config)
    # Toggling the cookie changes Piazza tool enablement -> restart needed.
    return settings_payload(requires_restart=changed)


def update_feishu_integration(query: QueryParams) -> dict[str, Any]:
    from nanobot.channels.feishu import FeishuConfig

    config = load_config()
    raw = _feishu_channel_config(config)
    feishu = FeishuConfig.model_validate(raw)
    changed = False
    if "app_id" in query or "appId" in query:
        app_id = (_query_first_alias(query, "app_id", "appId") or "").strip()
        if feishu.app_id != app_id:
            feishu.app_id = app_id
            changed = True
    if "app_secret" in query or "appSecret" in query:
        app_secret = (_query_first_alias(query, "app_secret", "appSecret") or "").strip()
        if feishu.app_secret != app_secret:
            feishu.app_secret = app_secret
            changed = True
    if "enabled" in query:
        enabled = (_query_first(query, "enabled") or "").strip().lower() in {"1", "true", "yes", "on"}
        if feishu.enabled != enabled:
            feishu.enabled = enabled
            changed = True
    if "domain" in query:
        domain = (_query_first(query, "domain") or "").strip().lower()
        if domain not in {"feishu", "lark"}:
            raise WebUISettingsError("domain must be feishu or lark")
        if feishu.domain != domain:
            feishu.domain = domain
            changed = True
    if changed:
        config.channels.feishu = feishu.model_dump(by_alias=True)
        save_config(config)
    # Feishu is a long-lived channel connection; a restart re-establishes it.
    return settings_payload(requires_restart=changed)


def _find_custom_site(config: Any, name: str) -> Any | None:
    return next(
        (site for site in config.tools.integrations.custom_sites if site.name == name),
        None,
    )


def create_custom_site(query: QueryParams) -> dict[str, Any]:
    from nanobot.config.schema import CustomSiteConfig

    name = (_query_first(query, "name") or "").strip()
    base_url = (_query_first_alias(query, "base_url", "baseUrl") or "").strip()
    auth_kind = (_query_first_alias(query, "auth_kind", "authKind") or "cookie").strip().lower()
    auth_value = (_query_first_alias(query, "auth_value", "authValue") or "").strip()
    if not name:
        raise WebUISettingsError("name is required")
    if not base_url:
        raise WebUISettingsError("base_url is required")
    if auth_kind not in _CUSTOM_SITE_AUTH_KINDS:
        raise WebUISettingsError("auth_kind must be cookie, bearer, or header")

    config = load_config()
    if _find_custom_site(config, name) is not None:
        raise WebUISettingsError("custom site already exists", status=409)
    try:
        site = CustomSiteConfig(
            name=name, base_url=base_url, auth_kind=auth_kind, auth_value=auth_value
        )
    except Exception as exc:
        raise WebUISettingsError(str(exc)) from exc
    was_empty = not config.tools.integrations.custom_sites
    config.tools.integrations.custom_sites.append(site)
    save_config(config)
    # The first configured site enables the custom_site_read tool.
    return settings_payload(requires_restart=was_empty)


def update_custom_site(query: QueryParams) -> dict[str, Any]:
    name = (_query_first(query, "name") or "").strip()
    if not name:
        raise WebUISettingsError("name is required")
    config = load_config()
    site = _find_custom_site(config, name)
    if site is None:
        raise WebUISettingsError("unknown custom site", status=404)
    changed = False
    if "base_url" in query or "baseUrl" in query:
        value = (_query_first_alias(query, "base_url", "baseUrl") or "").strip()
        if value and site.base_url != value:
            site.base_url = value
            changed = True
    if "auth_kind" in query or "authKind" in query:
        value = (_query_first_alias(query, "auth_kind", "authKind") or "").strip().lower()
        if value not in _CUSTOM_SITE_AUTH_KINDS:
            raise WebUISettingsError("auth_kind must be cookie, bearer, or header")
        if site.auth_kind != value:
            site.auth_kind = value
            changed = True
    if "auth_value" in query or "authValue" in query:
        value = (_query_first_alias(query, "auth_value", "authValue") or "").strip()
        if site.auth_value != value:
            site.auth_value = value
            changed = True
    if changed:
        save_config(config)
    # Editing an existing site does not change tool enablement.
    return settings_payload(requires_restart=False)


def delete_custom_site(query: QueryParams) -> dict[str, Any]:
    name = (_query_first(query, "name") or "").strip()
    if not name:
        raise WebUISettingsError("name is required")
    config = load_config()
    sites = config.tools.integrations.custom_sites
    remaining = [site for site in sites if site.name != name]
    if len(remaining) == len(sites):
        raise WebUISettingsError("unknown custom site", status=404)
    config.tools.integrations.custom_sites = remaining
    save_config(config)
    # Removing the last site disables the custom_site_read tool.
    return settings_payload(requires_restart=not remaining)


def _find_discourse_site(config: Any, name: str) -> Any | None:
    return next(
        (site for site in config.tools.integrations.discourse_sites if site.name == name),
        None,
    )


def create_discourse_site(query: QueryParams) -> dict[str, Any]:
    from nanobot.config.schema import DiscourseSiteConfig

    name = (_query_first(query, "name") or "").strip()
    base_url = (_query_first_alias(query, "base_url", "baseUrl") or "").strip()
    cookie = (_query_first_alias(query, "session_cookie", "sessionCookie") or "").strip()
    if not name:
        raise WebUISettingsError("name is required")
    if not base_url:
        raise WebUISettingsError("base_url is required")

    config = load_config()
    if _find_discourse_site(config, name) is not None:
        raise WebUISettingsError("discourse forum already exists", status=409)
    try:
        site = DiscourseSiteConfig(name=name, base_url=base_url, session_cookie=cookie)
    except Exception as exc:
        raise WebUISettingsError(str(exc)) from exc
    # Enablement flips when the first cookie-bearing forum appears.
    had_usable = any(s.session_cookie for s in config.tools.integrations.discourse_sites)
    config.tools.integrations.discourse_sites.append(site)
    save_config(config)
    return settings_payload(requires_restart=(bool(cookie) and not had_usable))


def update_discourse_site(query: QueryParams) -> dict[str, Any]:
    name = (_query_first(query, "name") or "").strip()
    if not name:
        raise WebUISettingsError("name is required")
    config = load_config()
    site = _find_discourse_site(config, name)
    if site is None:
        raise WebUISettingsError("unknown discourse forum", status=404)
    had_cookie = bool(site.session_cookie)
    changed = False
    if "base_url" in query or "baseUrl" in query:
        value = (_query_first_alias(query, "base_url", "baseUrl") or "").strip()
        if value and site.base_url != value:
            site.base_url = value
            changed = True
    if "session_cookie" in query or "sessionCookie" in query:
        value = (_query_first_alias(query, "session_cookie", "sessionCookie") or "").strip()
        if site.session_cookie != value:
            site.session_cookie = value
            changed = True
    if changed:
        save_config(config)
    # Adding/removing the cookie flips tool enablement -> restart needed.
    restart = changed and (had_cookie != bool(site.session_cookie))
    return settings_payload(requires_restart=restart)


def delete_discourse_site(query: QueryParams) -> dict[str, Any]:
    name = (_query_first(query, "name") or "").strip()
    if not name:
        raise WebUISettingsError("name is required")
    config = load_config()
    sites = config.tools.integrations.discourse_sites
    remaining = [site for site in sites if site.name != name]
    if len(remaining) == len(sites):
        raise WebUISettingsError("unknown discourse forum", status=404)
    removed_usable = any(s.session_cookie for s in sites if s.name == name)
    still_usable = any(s.session_cookie for s in remaining)
    config.tools.integrations.discourse_sites = remaining
    save_config(config)
    # Removing the last usable forum disables the discourse tools.
    return settings_payload(requires_restart=(removed_usable and not still_usable))


def update_network_safety_settings(query: QueryParams) -> dict[str, Any]:
    raw_allow = (
        _query_first_alias(query, "webui_allow_local_service_access", "webuiAllowLocalServiceAccess")
        or _query_first_alias(query, "allow_local_preview_access", "allowLocalPreviewAccess")
    )
    raw_default_access_mode = _query_first_alias(query, "webui_default_access_mode", "webuiDefaultAccessMode")
    if raw_allow is None and raw_default_access_mode is None:
        raise WebUISettingsError("webui_allow_local_service_access or webui_default_access_mode is required")

    config = load_config()
    changed = False
    if raw_allow is not None:
        webui_allow_local_service_access = _parse_bool(raw_allow, "webui_allow_local_service_access")
        if config.tools.webui_allow_local_service_access != webui_allow_local_service_access:
            config.tools.webui_allow_local_service_access = webui_allow_local_service_access
            changed = True

    if changed:
        save_config(config)
    if raw_default_access_mode is not None:
        default_access_mode = raw_default_access_mode.strip().lower()
        if default_access_mode == "restricted":
            default_access_mode = "default"
        if default_access_mode not in {"default", "full"}:
            raise WebUISettingsError("webui_default_access_mode must be default or full")
        try:
            write_webui_default_access_mode(default_access_mode)
        except ValueError as exc:
            raise WebUISettingsError(str(exc)) from exc
    return settings_payload(requires_restart=changed)


def update_web_search_settings(query: QueryParams) -> dict[str, Any]:
    provider_name = (_query_first(query, "provider") or "").strip().lower()
    provider_option = _WEB_SEARCH_PROVIDER_BY_NAME.get(provider_name)
    if provider_option is None:
        raise WebUISettingsError("unknown web search provider")

    config = load_config()
    search_config = config.tools.web.search
    web_config = config.tools.web
    previous_provider = search_config.provider
    changed = False
    restart_required = False

    def set_search_value(attr: str, value: object) -> None:
        nonlocal changed
        if getattr(search_config, attr) != value:
            setattr(search_config, attr, value)
            changed = True

    def set_fetch_value(attr: str, value: object) -> None:
        nonlocal changed
        if getattr(web_config.fetch, attr) != value:
            setattr(web_config.fetch, attr, value)
            changed = True

    if search_config.provider != provider_name:
        search_config.provider = provider_name
        changed = True

    credential = provider_option["credential"]
    if credential == "none":
        set_search_value("api_key", "")
        set_search_value("base_url", "")
    elif credential == "base_url":
        base_url = _query_first_alias(query, "base_url", "baseUrl")
        base_url = base_url.strip() if base_url is not None else None
        if not base_url and previous_provider == provider_name and search_config.base_url:
            base_url = search_config.base_url
        if not base_url:
            raise WebUISettingsError("base_url is required")
        set_search_value("base_url", base_url)
        set_search_value("api_key", "")
    else:
        api_key = _query_first_alias(query, "api_key", "apiKey")
        api_key = api_key.strip() if api_key is not None else None
        if not api_key and previous_provider == provider_name and search_config.api_key:
            api_key = search_config.api_key
        if not api_key:
            raise WebUISettingsError("api_key is required")
        set_search_value("api_key", api_key)
        set_search_value("base_url", "")

    max_results = _query_first_alias(query, "max_results", "maxResults")
    if max_results is not None:
        try:
            parsed = int(max_results)
        except ValueError:
            raise WebUISettingsError("max_results must be an integer") from None
        if parsed < 1 or parsed > 10:
            raise WebUISettingsError("max_results must be between 1 and 10")
        set_search_value("max_results", parsed)

    timeout = _query_first(query, "timeout")
    if timeout is not None:
        try:
            parsed_timeout = int(timeout)
        except ValueError:
            raise WebUISettingsError("timeout must be an integer") from None
        if parsed_timeout < 1 or parsed_timeout > 120:
            raise WebUISettingsError("timeout must be between 1 and 120")
        set_search_value("timeout", parsed_timeout)

    use_jina_reader = _query_first_alias(query, "use_jina_reader", "useJinaReader")
    if use_jina_reader is not None:
        normalized = use_jina_reader.strip().lower()
        if normalized not in {"1", "0", "true", "false", "yes", "no"}:
            raise WebUISettingsError("use_jina_reader must be boolean")
        previous_jina_reader = web_config.fetch.use_jina_reader
        set_fetch_value("use_jina_reader", normalized in {"1", "true", "yes"})
        if web_config.fetch.use_jina_reader != previous_jina_reader:
            restart_required = True

    if changed:
        save_config(config)
    return settings_payload(requires_restart=restart_required)
