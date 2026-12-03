"""Validation and request-local access for browser-owned runtime settings.

The normalized payload is intentionally memory-only. It may be attached to an
``InboundMessage.runtime_context`` but must never be copied into message
metadata, transcripts, sessions, configuration files, or logs.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

PERSONAL_RUNTIME_SCHEMA_VERSION = 1
MAX_PERSONAL_RUNTIME_BYTES = 256 * 1024
_MAX_SECRET_CHARS = 32_768
_MAX_URL_CHARS = 2_048
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class PersonalRuntimeConfigError(ValueError):
    pass


def _text(value: Any, limit: int, *, strip: bool = True) -> str:
    if not isinstance(value, str):
        return ""
    result = value.strip() if strip else value
    return result[:limit]


def _url(value: Any) -> str:
    result = _text(value, _MAX_URL_CHARS)
    if not result:
        return ""
    parsed = urlparse(result)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return ""
    return result.rstrip("/")


def _bounded_int(value: Any, *, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(parsed, maximum))


def _site_rows(raw: Any, *, discourse: bool) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw[:32]:
        if not isinstance(item, Mapping):
            continue
        name = _text(item.get("name"), 64)
        base_url = _url(item.get("base_url", item.get("baseUrl")))
        key = name.lower()
        if not name or _NAME_RE.fullmatch(name) is None or not base_url or key in seen:
            continue
        seen.add(key)
        if discourse:
            rows.append(
                {
                    "name": name,
                    "base_url": base_url,
                    "session_cookie": _text(
                        item.get("session_cookie", item.get("sessionCookie")),
                        _MAX_SECRET_CHARS,
                    ),
                    "use_proxy": bool(item.get("use_proxy", item.get("useProxy", False))),
                }
            )
            continue
        auth_kind = _text(item.get("auth_kind", item.get("authKind")), 16).lower()
        if auth_kind not in {"cookie", "bearer", "header"}:
            auth_kind = "cookie"
        rows.append(
            {
                "name": name,
                "base_url": base_url,
                "auth_kind": auth_kind,
                "auth_value": _text(
                    item.get("auth_value", item.get("authValue")),
                    _MAX_SECRET_CHARS,
                ),
            }
        )
    return rows


def _mcp_servers(raw: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return {}
    from nanobot.config.schema import MCPServerConfig

    result: dict[str, dict[str, Any]] = {}
    for raw_name, value in list(raw.items())[:32]:
        name = _text(raw_name, 64).lower()
        if not name or _NAME_RE.fullmatch(name) is None or not isinstance(value, Mapping):
            continue
        try:
            cfg = MCPServerConfig.model_validate(dict(value))
        except Exception:
            continue
        result[name] = cfg.model_dump(mode="json", by_alias=True)
    return result


def normalize_personal_runtime_config(raw: Any) -> dict[str, Any]:
    """Return a bounded canonical payload or raise when the frame is oversized."""

    if not isinstance(raw, Mapping):
        raw = {}
    try:
        encoded_size = len(json.dumps(raw, ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError) as exc:
        raise PersonalRuntimeConfigError("personal runtime config must be JSON") from exc
    if encoded_size > MAX_PERSONAL_RUNTIME_BYTES:
        raise PersonalRuntimeConfigError("personal runtime config is too large")

    integrations = raw.get("integrations")
    if not isinstance(integrations, Mapping):
        integrations = {}
    canvas = integrations.get("canvas")
    canvas = canvas if isinstance(canvas, Mapping) else {}
    github = integrations.get("github")
    github = github if isinstance(github, Mapping) else {}
    piazza = integrations.get("piazza")
    piazza = piazza if isinstance(piazza, Mapping) else {}
    web_search = raw.get("web_search", raw.get("webSearch"))
    web_search = web_search if isinstance(web_search, Mapping) else {}

    normalized = {
        "schema_version": PERSONAL_RUNTIME_SCHEMA_VERSION,
        "integrations": {
            "canvas": {
                "token": _text(canvas.get("token"), _MAX_SECRET_CHARS),
                "base_url": _url(canvas.get("base_url", canvas.get("baseUrl"))),
            },
            "github": {
                "token": _text(github.get("token"), _MAX_SECRET_CHARS),
            },
            "piazza": {
                "session_cookie": _text(
                    piazza.get("session_cookie", piazza.get("sessionCookie")),
                    _MAX_SECRET_CHARS,
                ),
                "base_url": _url(piazza.get("base_url", piazza.get("baseUrl"))),
                "use_proxy": bool(piazza.get("use_proxy", piazza.get("useProxy", False))),
            },
            "discourse_sites": _site_rows(
                integrations.get("discourse_sites", integrations.get("discourseSites")),
                discourse=True,
            ),
            "custom_sites": _site_rows(
                integrations.get("custom_sites", integrations.get("customSites")),
                discourse=False,
            ),
        },
        "web_search": {
            "provider": _text(web_search.get("provider"), 64).lower(),
            "api_key": _text(
                web_search.get("api_key", web_search.get("apiKey")),
                _MAX_SECRET_CHARS,
            ),
            "base_url": _url(web_search.get("base_url", web_search.get("baseUrl"))),
            "max_results": _bounded_int(
                web_search.get("max_results", 5),
                default=5,
                minimum=1,
                maximum=20,
            ),
            "timeout": _bounded_int(
                web_search.get("timeout", 10),
                default=10,
                minimum=1,
                maximum=120,
            ),
            "use_jina_reader": bool(
                web_search.get("use_jina_reader", web_search.get("useJinaReader", True))
            ),
        },
        "mcp_servers": _mcp_servers(raw.get("mcp_servers", raw.get("mcpServers"))),
    }
    if len(json.dumps(normalized, ensure_ascii=False).encode("utf-8")) > MAX_PERSONAL_RUNTIME_BYTES:
        raise PersonalRuntimeConfigError("personal runtime config is too large")
    return normalized


def current_personal_runtime_config() -> Mapping[str, Any] | None:
    """Return the active request's private payload without exposing it in metadata."""

    from nanobot.agent.tools.context import current_request_context

    ctx = current_request_context()
    if ctx is None or not isinstance(ctx.runtime_context, Mapping):
        return None
    payload = ctx.runtime_context.get("personal_runtime_config")
    return payload if isinstance(payload, Mapping) else None


def personal_integration(name: str) -> tuple[bool, Mapping[str, Any] | list[Any] | None]:
    """Return ``(personal_mode, section)`` for an integration name."""

    payload = current_personal_runtime_config()
    if payload is None:
        return False, None
    integrations = payload.get("integrations")
    if not isinstance(integrations, Mapping):
        return True, None
    section = integrations.get(name)
    return True, section if isinstance(section, (Mapping, list)) else None
