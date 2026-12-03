"""HTTP route adapter for WebUI Settings APIs.

Keep WebUI Settings route handlers here, not in ``channels/websocket.py``.
The websocket channel owns transport concerns; this module owns WebUI Settings
request mapping and response shaping.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

from websockets.http11 import Request as WsRequest
from websockets.http11 import Response

from nanobot.agent.tools.mcp import request_mcp_reload
from nanobot.bus.queue import MessageBus
from nanobot.webui.cli_apps_api import cli_apps_action, cli_apps_payload
from nanobot.webui.mcp_presets_api import mcp_presets_settings_action
from nanobot.webui.settings_api import (
    WebUISettingsError,
    create_custom_site,
    create_discourse_site,
    create_model_configuration,
    decorate_settings_payload,
    delete_custom_site,
    delete_discourse_site,
    provider_models_payload,
    settings_payload,
    settings_usage_payload,
    update_agent_settings,
    update_canvas_integration,
    update_custom_site,
    update_discourse_site,
    update_feishu_integration,
    update_github_integration,
    update_model_configuration,
    update_network_safety_settings,
    update_piazza_integration,
    update_provider_settings,
    update_web_search_settings,
)
from nanobot.webui.version_check import check_for_update

QueryParams = dict[str, list[str]]

_MCP_VALUES_HEADER = "X-Nanobot-MCP-Values"
_MCP_VALUES_HEADER_MAX_BYTES = 64 * 1024

_MCP_PRESET_ACTIONS_BY_PATH = {
    "/api/settings/mcp-presets/enable": "enable",
    "/api/settings/mcp-presets/remove": "remove",
    "/api/settings/mcp-presets/test": "test",
    "/api/settings/mcp-presets/custom": "custom",
    "/api/settings/mcp-presets/import": "import",
    "/api/settings/mcp-presets/import-cursor": "import-cursor",
    "/api/settings/mcp-presets/tools": "tools",
}


class WebUISettingsRouter:
    """Route WebUI Settings HTTP requests behind a transport-neutral boundary."""

    def __init__(
        self,
        *,
        bus: MessageBus,
        logger: Any,
        check_api_token: Callable[[WsRequest], bool],
        parse_query: Callable[[str], QueryParams],
        json_response: Callable[[dict[str, Any]], Response],
        error_response: Callable[[int, str | None], Response],
        runtime_surface: str,
        runtime_capabilities: dict[str, Any],
        principal_for_request: Callable[[WsRequest], Any | None] | None = None,
        device_runtimes: Any | None = None,
    ) -> None:
        self.bus = bus
        self.logger = logger
        self._check_api_token = check_api_token
        self._parse_query = parse_query
        self._json_response = json_response
        self._error_response = error_response
        self._runtime_surface = runtime_surface
        self._runtime_capabilities = runtime_capabilities
        self._principal_for_request = principal_for_request
        self._device_runtimes = device_runtimes
        self._restart_sections: set[str] = set()

    async def dispatch(self, request: WsRequest, path: str) -> Response | None:
        if path == "/api/settings":
            return self._handle_settings(request)
        if path == "/api/settings/usage":
            return self._handle_settings_usage(request)
        if path == "/api/settings/update":
            return self._handle_settings_update(request)
        if path == "/api/settings/model-configurations/create":
            return self._handle_settings_model_configuration_create(request)
        if path == "/api/settings/model-configurations/update":
            return self._handle_settings_model_configuration_update(request)
        if path == "/api/settings/provider/update":
            return self._handle_settings_provider_update(request)
        if path == "/api/settings/provider-models":
            return await self._handle_settings_provider_models(request)
        if path == "/api/settings/web-search/update":
            return self._handle_settings_web_search_update(request)
        if path == "/api/settings/network-safety/update":
            return self._handle_settings_network_safety_update(request)
        if path == "/api/settings/integrations/canvas/update":
            return self._handle_integration(request, update_canvas_integration)
        if path == "/api/settings/integrations/github/update":
            return self._handle_integration(request, update_github_integration)
        if path == "/api/settings/integrations/piazza/update":
            return self._handle_integration(request, update_piazza_integration)
        if path == "/api/settings/integrations/feishu/update":
            return self._handle_integration(request, update_feishu_integration)
        if path == "/api/settings/integrations/custom-sites/create":
            return self._handle_integration(request, create_custom_site)
        if path == "/api/settings/integrations/custom-sites/update":
            return self._handle_integration(request, update_custom_site)
        if path == "/api/settings/integrations/custom-sites/delete":
            return self._handle_integration(request, delete_custom_site)
        if path == "/api/settings/integrations/discourse/create":
            return self._handle_integration(request, create_discourse_site)
        if path == "/api/settings/integrations/discourse/update":
            return self._handle_integration(request, update_discourse_site)
        if path == "/api/settings/integrations/discourse/delete":
            return self._handle_integration(request, delete_discourse_site)
        if path == "/api/settings/cli-apps":
            return self._handle_settings_cli_apps(request)
        if path == "/api/settings/cli-apps/install":
            return await self._handle_settings_cli_apps_action(request, "install")
        if path == "/api/settings/cli-apps/update":
            return await self._handle_settings_cli_apps_action(request, "update")
        if path == "/api/settings/cli-apps/uninstall":
            return await self._handle_settings_cli_apps_action(request, "uninstall")
        if path == "/api/settings/cli-apps/test":
            return await self._handle_settings_cli_apps_action(request, "test")
        if path == "/api/settings/mcp-presets":
            return await self._handle_settings_mcp_presets(request)
        if path == "/api/settings/version-check":
            return await self._handle_settings_version_check(request)
        mcp_action = _MCP_PRESET_ACTIONS_BY_PATH.get(path)
        if mcp_action is not None:
            return await self._handle_settings_mcp_presets(request, mcp_action)
        return None

    def _query(self, request: WsRequest) -> QueryParams:
        return self._parse_query(request.path)

    def _authorized(self, request: WsRequest) -> bool:
        return self._check_api_token(request)

    def _unauthorized(self) -> Response:
        return self._error_response(401, "Unauthorized")

    def _cli_scope(self, request: WsRequest) -> dict[str, Any]:
        if self._principal_for_request is None:
            return {}
        principal = self._principal_for_request(request)
        if principal is None or principal.is_admin:
            return {}
        if self._device_runtimes is None:
            raise WebUISettingsError("personal runtime is unavailable", status=503)
        return {
            "workspace": self._device_runtimes.workspace_path(principal),
            "data_dir": self._device_runtimes.cli_data_dir(principal),
        }

    def _personal_principal(self, request: WsRequest) -> Any | None:
        if self._principal_for_request is None:
            return None
        principal = self._principal_for_request(request)
        if principal is None or principal.is_admin:
            return None
        return principal

    def _personalize_settings_payload(
        self,
        principal: Any,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Remove administrator-only state from a device settings response."""
        if self._device_runtimes is None:
            raise WebUISettingsError("personal runtime is unavailable", status=503)

        personal = self._device_runtimes.personal_config(principal)
        integrations = personal.get("integrations", {})
        canvas = integrations.get("canvas", {})
        github = integrations.get("github", {})
        piazza = integrations.get("piazza", {})
        search = personal.get("web_search", {})
        mcp_servers = personal.get("mcp_servers", {})

        def secret_hint(value: Any) -> str | None:
            return "••••" if isinstance(value, str) and value else None

        providers = [
            {**row, "api_key_hint": None}
            for row in payload.get("providers", [])
            if isinstance(row, dict)
        ]
        web_search = {
            **payload.get("web_search", {}),
            "provider": str(search.get("provider") or "duckduckgo"),
            "api_key_hint": secret_hint(search.get("api_key")),
            "base_url": search.get("base_url") or None,
            "max_results": int(search.get("max_results") or 5),
            "timeout": int(search.get("timeout") or 10),
        }
        web = {
            **payload.get("web", {}),
            "proxy": None,
            "user_agent": None,
            "search": {
                "max_results": web_search["max_results"],
                "timeout": web_search["timeout"],
            },
            "fetch": {
                "use_jina_reader": bool(search.get("use_jina_reader", True)),
            },
        }
        runtime = {
            **payload.get("runtime", {}),
            "config_path": "Administrator managed",
            "workspace_path": "Personal device workspace",
        }
        advanced = dict(payload.get("advanced", {}))
        sandbox = dict(advanced.get("workspace_sandbox") or {})
        sandbox.update({
            "restrict_to_workspace": True,
            "workspace_root": "Personal device workspace",
        })
        advanced.update({
            "restrict_to_workspace": True,
            "workspace_sandbox": sandbox,
            "ssrf_whitelist_count": 0,
            "mcp_server_count": len(mcp_servers),
            "exec_path_prepend_set": False,
            "exec_path_append_set": False,
        })
        usage = settings_usage_payload(
            state_path=self._device_runtimes.usage_state_path(principal)
        )
        return {
            **payload,
            "personal_runtime": True,
            "providers": providers,
            "web_search": web_search,
            "web": web,
            "runtime": runtime,
            "usage": usage,
            "advanced": advanced,
            "integrations": {
                "canvas": {
                    "configured": bool(canvas.get("token")),
                    "token_hint": secret_hint(canvas.get("token")),
                    "base_url": canvas.get("base_url") or None,
                    "env_fallback": False,
                },
                "github": {
                    "configured": bool(github.get("token")),
                    "token_hint": secret_hint(github.get("token")),
                    "gh_cli_available": bool(
                        payload.get("integrations", {})
                        .get("github", {})
                        .get("gh_cli_available", False)
                    ),
                    "env_fallback": False,
                },
                "piazza": {
                    "configured": bool(piazza.get("session_cookie")),
                    "cookie_hint": secret_hint(piazza.get("session_cookie")),
                    "env_fallback": False,
                },
                "feishu": {
                    "configured": False,
                    "enabled": False,
                    "app_id_hint": None,
                    "domain": "feishu",
                },
                "discourse_sites": [
                    {
                        "name": row.get("name", ""),
                        "base_url": row.get("base_url", ""),
                        "configured": bool(row.get("session_cookie")),
                        "cookie_hint": secret_hint(row.get("session_cookie")),
                    }
                    for row in integrations.get("discourse_sites", [])
                    if isinstance(row, dict)
                ],
                "custom_sites": [
                    {
                        "name": row.get("name", ""),
                        "base_url": row.get("base_url", ""),
                        "auth_kind": row.get("auth_kind", "cookie"),
                        "auth_value_hint": secret_hint(row.get("auth_value")),
                    }
                    for row in integrations.get("custom_sites", [])
                    if isinstance(row, dict)
                ],
            },
            "requires_restart": False,
            "restart_required_sections": [],
            "apply_state": {"status": "idle", "sections": []},
        }

    def _with_restart_state(
        self,
        payload: dict[str, Any],
        *,
        section: str | None = None,
    ) -> dict[str, Any]:
        """Keep restart-required state alive for this gateway process."""
        if section and payload.get("requires_restart"):
            self._restart_sections.add(section)
        sections = sorted(self._restart_sections)
        payload = dict(payload)
        if sections:
            payload["requires_restart"] = True
        return decorate_settings_payload(
            payload,
            surface=self._runtime_surface,
            runtime_capability_overrides=self._runtime_capabilities,
            restart_required_sections=sections,
        )

    def _parse_mcp_settings_query(self, request: WsRequest) -> QueryParams:
        query = self._query(request)
        raw = request.headers.get(_MCP_VALUES_HEADER)
        if not raw:
            return query
        if len(raw.encode("utf-8")) > _MCP_VALUES_HEADER_MAX_BYTES:
            raise WebUISettingsError("MCP settings payload is too large")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise WebUISettingsError("invalid MCP settings payload") from exc
        if not isinstance(payload, dict):
            raise WebUISettingsError("MCP settings payload must be a JSON object")
        merged = {key: list(values) for key, values in query.items()}
        for key, value in payload.items():
            if not isinstance(key, str) or not key:
                raise WebUISettingsError("MCP settings payload contains an invalid key")
            if value is None:
                continue
            if isinstance(value, str):
                text = value.strip()
            else:
                text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            if text:
                merged[key] = [text]
        return merged

    def _handle_settings(self, request: WsRequest) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            payload = self._with_restart_state(
                settings_payload(
                    surface=self._runtime_surface,
                    runtime_capability_overrides=self._runtime_capabilities,
                )
            )
            principal = self._personal_principal(request)
            if principal is not None:
                payload = self._personalize_settings_payload(principal, payload)
        except WebUISettingsError as e:
            return self._error_response(e.status, e.message)
        return self._json_response(payload)

    def _handle_settings_usage(self, request: WsRequest) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        principal = self._personal_principal(request)
        if principal is None:
            return self._json_response(settings_usage_payload())
        if self._device_runtimes is None:
            return self._error_response(503, "personal runtime is unavailable")
        return self._json_response(
            settings_usage_payload(
                state_path=self._device_runtimes.usage_state_path(principal)
            )
        )

    def _handle_settings_update(self, request: WsRequest) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            payload = update_agent_settings(self._query(request))
        except WebUISettingsError as e:
            return self._error_response(e.status, e.message)
        return self._json_response(self._with_restart_state(payload, section="runtime"))

    def _handle_settings_model_configuration_create(self, request: WsRequest) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            payload = create_model_configuration(self._query(request))
        except WebUISettingsError as e:
            return self._error_response(e.status, e.message)
        return self._json_response(self._with_restart_state(payload))

    def _handle_settings_model_configuration_update(self, request: WsRequest) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            payload = update_model_configuration(self._query(request))
        except WebUISettingsError as e:
            return self._error_response(e.status, e.message)
        return self._json_response(self._with_restart_state(payload))

    def _handle_settings_provider_update(self, request: WsRequest) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            payload = update_provider_settings(self._query(request))
        except WebUISettingsError as e:
            return self._error_response(e.status, e.message)
        return self._json_response(self._with_restart_state(payload))

    def _handle_integration(
        self,
        request: WsRequest,
        handler: Callable[[QueryParams], dict[str, Any]],
    ) -> Response:
        """Shared adapter for integration credential mutations."""
        if not self._authorized(request):
            return self._unauthorized()
        try:
            payload = handler(self._query(request))
        except WebUISettingsError as e:
            return self._error_response(e.status, e.message)
        return self._json_response(self._with_restart_state(payload, section="runtime"))

    async def _handle_settings_provider_models(self, request: WsRequest) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            payload = await asyncio.to_thread(provider_models_payload, self._query(request))
        except WebUISettingsError as e:
            return self._error_response(e.status, e.message)
        except Exception:
            self.logger.exception("failed to load provider model list")
            return self._error_response(500, "failed to load provider model list")
        return self._json_response(payload)

    def _handle_settings_web_search_update(self, request: WsRequest) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            payload = update_web_search_settings(self._query(request))
        except WebUISettingsError as e:
            return self._error_response(e.status, e.message)
        return self._json_response(self._with_restart_state(payload, section="browser"))

    def _handle_settings_network_safety_update(self, request: WsRequest) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            payload = update_network_safety_settings(self._query(request))
        except WebUISettingsError as e:
            return self._error_response(e.status, e.message)
        return self._json_response(self._with_restart_state(payload, section="runtime"))

    def _handle_settings_cli_apps(self, request: WsRequest) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            payload = cli_apps_payload(**self._cli_scope(request))
        except WebUISettingsError as e:
            return self._error_response(e.status, e.message)
        except Exception:
            self.logger.exception("failed to load CLI Apps payload")
            return self._error_response(500, "failed to load CLI Apps")
        return self._json_response(payload)

    async def _handle_settings_cli_apps_action(
        self,
        request: WsRequest,
        action: str,
    ) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            payload = await asyncio.to_thread(
                cli_apps_action,
                action,
                self._query(request),
                **self._cli_scope(request),
            )
        except WebUISettingsError as e:
            return self._error_response(e.status, e.message)
        except Exception as e:
            status = getattr(e, "status", 500)
            message = getattr(e, "message", str(e))
            if status >= 500:
                self.logger.exception("CLI Apps action '{}' failed", action)
            return self._error_response(status, message)
        return self._json_response(payload)

    async def _handle_settings_mcp_presets(
        self,
        request: WsRequest,
        action: str | None = None,
    ) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            principal = self._personal_principal(request)
            if principal is not None:
                if self._device_runtimes is None:
                    return self._error_response(503, "personal runtime is unavailable")
                payload = await self._device_runtimes.mcp_settings_action(
                    principal,
                    action,
                    self._parse_mcp_settings_query(request),
                )
                return self._json_response(payload)
            payload = await mcp_presets_settings_action(
                action,
                self._parse_mcp_settings_query(request),
                reload_mcp=lambda: request_mcp_reload(self.bus),
            )
        except Exception as e:
            status = getattr(e, "status", 500)
            message = getattr(e, "message", str(e))
            if status >= 500:
                self.logger.exception("MCP preset action '{}' failed", action or "list")
            return self._error_response(status, message)
        if action is None:
            return self._json_response(payload)
        return self._json_response(self._with_restart_state(payload, section="runtime"))

    async def _handle_settings_version_check(self, request: WsRequest) -> Response:
        if not self._authorized(request):
            return self._unauthorized()
        try:
            update_info = await asyncio.to_thread(check_for_update)
        except Exception:
            self.logger.exception("version check failed")
            return self._error_response(500, "version check failed")
        return self._json_response({
            "updateAvailable": update_info,
        })
