"""HTTP API handler extracted from WebSocketChannel.

Handles all non-WebSocket HTTP routes: bootstrap, sessions, settings,
media, commands, sidebar state, static file serving, and token management.

Also houses shared HTTP utility functions used by both this module and
``websocket.py`` to avoid circular imports.
"""

from __future__ import annotations

import json
import mimetypes
import re
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loguru import logger
from websockets.http11 import Request as WsRequest
from websockets.http11 import Response

from nanobot.command.builtin import builtin_command_palette
from nanobot.utils.subagent_channel_display import scrub_subagent_messages_for_channel
from nanobot.webui.devices import (
    LEGACY_ADMIN,
    DevicePrincipal,
    DeviceRegistry,
    principal_can_access_chat,
)
from nanobot.webui.file_preview import WebUIFilePreviewError, file_preview_payload
from nanobot.webui.gateway_tokens import GatewayGrant, GatewayTokenStore, token_response_payload
from nanobot.webui.http_utils import (
    case_insensitive_header as _case_insensitive_header,
)
from nanobot.webui.http_utils import (
    host_for_url as _host_for_url,
)
from nanobot.webui.http_utils import (
    http_error as _http_error,
)
from nanobot.webui.http_utils import (
    http_json_response as _http_json_response,
)
from nanobot.webui.http_utils import (
    http_response as _http_response,
)
from nanobot.webui.http_utils import (
    is_localhost as _is_localhost,
)
from nanobot.webui.http_utils import (
    issue_route_secret_matches as _issue_route_secret_matches,
)
from nanobot.webui.http_utils import (
    normalize_config_path as _normalize_config_path,
)
from nanobot.webui.http_utils import (
    parse_query as _parse_query,
)
from nanobot.webui.http_utils import (
    parse_request_path as _parse_request_path,
)
from nanobot.webui.http_utils import (
    query_first as _query_first,
)
from nanobot.webui.http_utils import (
    safe_host_header as _safe_host_header,
)
from nanobot.webui.media_gateway import WebUIMediaGateway
from nanobot.webui.session_automations import session_automations_payload
from nanobot.webui.session_list_index import list_webui_sessions
from nanobot.webui.sidebar_state import (
    read_webui_sidebar_state,
    write_webui_sidebar_state,
)
from nanobot.webui.skills_api import webui_skill_detail_payload, webui_skills_payload
from nanobot.webui.thread_disk import delete_webui_thread
from nanobot.webui.transcript import build_webui_thread_response
from nanobot.webui.workspaces import WebUIWorkspaceController

if TYPE_CHECKING:
    from nanobot.bus.queue import MessageBus
    from nanobot.cron.service import CronService
    from nanobot.session.manager import SessionManager

# PWA manifest: not a standard mimetype on all platforms, so register it so the
# static server serves manifest.webmanifest with the correct content type.
mimetypes.add_type("application/manifest+json", ".webmanifest")

# Files that must never be cached long-term: the app entry and the PWA control
# files (a stale, immutable service worker would never pick up new deploys).
_STATIC_NO_CACHE = frozenset({"index.html", "sw.js", "manifest.webmanifest"})


def _decode_api_key(raw_key: str) -> str | None:
    from urllib.parse import unquote

    key = unquote(raw_key)
    _api_key_re = re.compile(r"^[A-Za-z0-9_:.-]{1,128}$")
    if _api_key_re.match(key) is None:
        return None
    return key


def _default_model_name_from_config() -> str | None:
    try:
        from nanobot.config.loader import load_config
        model = load_config().resolve_preset().model.strip()
        return model or None
    except Exception as e:
        logger.debug("bootstrap model_name could not load from config: {}", e)
        return None


def _resolve_bootstrap_model_name(
    runtime_name: Callable[[], str | None] | None,
) -> str:
    if runtime_name is not None:
        try:
            raw = runtime_name()
        except Exception as e:
            logger.debug("bootstrap runtime model resolver failed: {}", e)
        else:
            if isinstance(raw, str):
                stripped = raw.strip()
                if stripped:
                    return stripped
    return _default_model_name_from_config() or ""


# ---------------------------------------------------------------------------
# GatewayHTTPHandler
# ---------------------------------------------------------------------------


class GatewayHTTPHandler:
    """Handles all HTTP routes served alongside the WebSocket endpoint.

    Routes HTTP requests and delegates stateful work to explicit gateway
    services owned by the composition layer.
    """

    def __init__(
        self,
        *,
        config: Any,  # WebSocketConfig
        session_manager: SessionManager | None,
        static_dist_path: Path | None,
        runtime_model_name: Callable[[], str | None] | None,
        runtime_surface: str,
        runtime_capabilities_overrides: dict[str, Any] | None,
        bus: MessageBus,
        tokens: GatewayTokenStore,
        media: WebUIMediaGateway,
        workspaces: WebUIWorkspaceController,
        skills_workspace_path: Path,
        disabled_skills: set[str] | None = None,
        cron_service: CronService | None = None,
        devices: DeviceRegistry | None = None,
        device_runtimes: Any | None = None,
        log: Any = logger,
    ) -> None:
        self.config = config
        self.session_manager = session_manager
        self.static_dist_path = static_dist_path
        self.runtime_model_name = runtime_model_name
        self.bus = bus
        self.tokens = tokens
        self.media = media
        self.workspaces = workspaces
        self.skills_workspace_path = skills_workspace_path
        self.disabled_skills = disabled_skills or set()
        self.cron_service = cron_service
        self.devices = devices
        self.device_runtimes = device_runtimes
        self._log = log
        self._runtime_surface = runtime_surface

        from nanobot.webui.settings_api import runtime_capabilities as _rc
        from nanobot.webui.settings_routes import WebUISettingsRouter

        self._capabilities = _rc(runtime_surface, runtime_capabilities_overrides or {})
        self.settings_routes = WebUISettingsRouter(
            bus=bus,
            logger=self._log,
            check_api_token=self.check_api_token,
            parse_query=_parse_query,
            json_response=_http_json_response,
            error_response=_http_error,
            runtime_surface=runtime_surface,
            runtime_capabilities=self._capabilities,
            principal_for_request=self._principal_for_request,
            device_runtimes=self.device_runtimes,
        )

    def workspace_controls_available(self, connection: Any) -> bool:
        return self._runtime_surface == "native" or _is_localhost(connection)

    # -- Token management ---------------------------------------------------

    def check_api_token(self, request: WsRequest) -> bool:
        return self.tokens.check_api_token(request)

    def api_grant(self, request: WsRequest) -> GatewayGrant | None:
        return self.tokens.api_grant(request)

    def _principal_for_request(self, request: WsRequest) -> DevicePrincipal | None:
        grant = self.api_grant(request)
        return grant.principal if grant is not None else None

    def _sessions_for(self, principal: DevicePrincipal) -> Any | None:
        if not principal.is_admin:
            if self.device_runtimes is None:
                return None
            return self.device_runtimes.session_manager(principal)
        return self.session_manager

    def _cron_for(self, principal: DevicePrincipal) -> Any | None:
        if not principal.is_admin:
            if self.device_runtimes is None:
                return None
            return self.device_runtimes.cron_service(principal)
        return self.cron_service

    def _workspaces_for(self, principal: DevicePrincipal) -> WebUIWorkspaceController:
        if not principal.is_admin:
            if self.device_runtimes is None:
                raise RuntimeError("personal runtime is unavailable")
            return self.device_runtimes.workspace_controller(principal)
        return self.workspaces

    def _webui_state_dir(self, principal: DevicePrincipal) -> Path | None:
        if not principal.is_admin:
            if self.device_runtimes is None:
                return None
            return self.device_runtimes.webui_state_dir(principal)
        return None

    def _authorized_session(
        self, request: WsRequest, decoded_key: str,
    ) -> tuple[DevicePrincipal, Any, WebUIWorkspaceController] | None:
        principal = self._principal_for_request(request)
        if principal is None or not _is_websocket_channel_session_key(decoded_key):
            return None
        chat_id = decoded_key.split(":", 1)[1]
        if bool(getattr(self.config, "device_isolation", False)) and not principal_can_access_chat(
            principal, chat_id
        ):
            return None
        return principal, self._sessions_for(principal), self._workspaces_for(principal)

    @staticmethod
    def _settings_route_requires_admin(path: str) -> bool:
        read_only = {
            "/api/settings",
            "/api/settings/usage",
            "/api/settings/version-check",
            "/api/settings/cli-apps",
            "/api/settings/mcp-presets",
        }
        if path.startswith("/api/settings/cli-apps"):
            return False
        if path.startswith("/api/settings/mcp-presets"):
            return False
        return path not in read_only

    # -- Main dispatch ------------------------------------------------------

    async def dispatch(self, connection: Any, request: WsRequest) -> Any | None:
        """Route an HTTP request. Returns Response or None."""
        got, _ = _parse_request_path(request.path)

        # Token issue endpoint
        if self.config.token_issue_path:
            issue_expected = _normalize_config_path(self.config.token_issue_path)
            if got == issue_expected:
                return self._handle_token_issue(connection, request)

        # Bootstrap
        if got == "/webui/bootstrap":
            return self._handle_bootstrap(connection, request)

        # A user grant must never fall through to legacy administrator state
        # when the isolated runtime composition is absent or failed to start.
        if (
            bool(getattr(self.config, "device_isolation", False))
            and got.startswith("/api/")
            and not got.startswith("/api/media/")
        ):
            principal = self._principal_for_request(request)
            if (
                principal is not None
                and not principal.is_admin
                and self.device_runtimes is None
            ):
                if got.startswith("/api/settings") and self._settings_route_requires_admin(got):
                    return _http_error(403, "administrator access required")
                return _http_error(503, "personal runtime is unavailable")

        # Settings routes (delegated)
        if got.startswith("/api/settings") and bool(
            getattr(self.config, "device_isolation", False)
        ):
            principal = self._principal_for_request(request)
            if principal is None:
                return _http_error(401, "Unauthorized")
            if self._settings_route_requires_admin(got) and not principal.is_admin:
                return _http_error(403, "administrator access required")
        response = await self.settings_routes.dispatch(request, got)
        if response is not None:
            return response

        # Session routes
        response = self._dispatch_session_routes(request, got)
        if response is not None:
            return response

        # Media routes
        response = self._dispatch_media_routes(request, got)
        if response is not None:
            return response

        # Misc routes
        response = self._dispatch_misc_routes(connection, request, got)
        if response is not None:
            return response

        # API 404 (never serve SPA for /api/ routes)
        if got.startswith("/api/"):
            return _http_error(404, "API route not found")

        # Static SPA serving
        if self.static_dist_path is not None:
            response = self._serve_static(got)
            if response is not None:
                return response

        return connection.respond(404, "Not Found")

    # -- Token issue --------------------------------------------------------

    def _handle_token_issue(self, connection: Any, request: Any) -> Any:
        secret = self.config.token_issue_secret.strip() or self.config.token.strip()
        if bool(getattr(self.config, "device_isolation", False)) and not secret:
            return _http_error(403, "administrator token issuance is disabled")
        if secret:
            if not _issue_route_secret_matches(request.headers, secret):
                return connection.respond(401, "Unauthorized")
        else:
            self._log.warning(
                "token_issue_path is set but token_issue_secret is empty; "
                "any client can obtain connection tokens — set token_issue_secret for production."
            )
        if not self.tokens.can_issue():
            self._log.error(
                "too many outstanding issued tokens ({}), rejecting issuance",
                len(self.tokens.issued_tokens),
            )
            return _http_json_response({"error": "too many outstanding tokens"}, status=429)
        token_value = self.tokens.issue_token(
            self.config.token_ttl_s,
            principal=LEGACY_ADMIN,
        )
        return _http_json_response(
            token_response_payload(token_value, self.config.token_ttl_s),
            extra_headers=[("Cache-Control", "no-store")],
        )

    # -- Bootstrap ----------------------------------------------------------

    def _handle_bootstrap(self, connection: Any, request: Any) -> Response:
        if bool(getattr(self.config, "device_isolation", False)):
            return self._handle_device_bootstrap(connection, request)
        secret = self.config.token_issue_secret.strip() or self.config.token.strip()
        if secret:
            if not _issue_route_secret_matches(request.headers, secret):
                return _http_error(401, "Unauthorized")
        elif not _is_localhost(connection):
            return _http_error(403, "bootstrap is localhost-only")

        if not self.tokens.can_issue(include_api_token=True):
            return _http_response(
                json.dumps({"error": "too many outstanding tokens"}).encode("utf-8"),
                status=429,
                content_type="application/json; charset=utf-8",
            )
        token = self.tokens.issue_token(self.config.token_ttl_s, api_token=True)

        ws_url = self._bootstrap_ws_url(request)
        expected_path = _normalize_config_path(self.config.path)
        return _http_json_response(
            {
                "token": token,
                "ws_path": expected_path,
                "ws_url": ws_url,
                "expires_in": self.config.token_ttl_s,
                "model_name": _resolve_bootstrap_model_name(self.runtime_model_name),
                "runtime_surface": self._runtime_surface,
                "runtime_capabilities": self._capabilities,
            },
            extra_headers=[("Cache-Control", "no-store")],
        )

    def _handle_device_bootstrap(self, connection: Any, request: Any) -> Response:
        """Authenticate/enrol a browser and issue principal-scoped tokens."""

        assert self.devices is not None
        headers = getattr(request, "headers", {}) or {}
        device_token = _case_insensitive_header(headers, "X-Nanobot-Device-Token").strip()
        principal = self.devices.authenticate(device_token) if device_token else None
        enrolled_token: str | None = None

        if principal is None:
            enrollment_secret = self.config.device_enrollment_secret.strip()
            admin_secret = self.config.token_issue_secret.strip() or self.config.token.strip()
            if enrollment_secret and _issue_route_secret_matches(headers, enrollment_secret):
                try:
                    principal, enrolled_token = self.devices.enroll()
                except RuntimeError:
                    return _http_error(429, "device registry is full")
            elif admin_secret and _issue_route_secret_matches(headers, admin_secret):
                principal = LEGACY_ADMIN
            elif not enrollment_secret and not admin_secret and _is_localhost(connection):
                try:
                    principal, enrolled_token = self.devices.enroll()
                except RuntimeError:
                    return _http_error(429, "device registry is full")
            else:
                return _http_error(401, "Unauthorized")

        if not self.tokens.can_issue(include_api_token=True):
            return _http_error(429, "too many outstanding tokens")
        token = self.tokens.issue_token(
            self.config.token_ttl_s,
            api_token=True,
            principal=principal,
        )
        ws_url = self._bootstrap_ws_url(request)
        expected_path = _normalize_config_path(self.config.path)
        secure = ws_url.lower().startswith("wss://")
        payload: dict[str, Any] = {
            "token": token,
            "ws_path": expected_path,
            "ws_url": ws_url,
            "expires_in": self.config.token_ttl_s,
            "model_name": _resolve_bootstrap_model_name(self.runtime_model_name),
            "runtime_surface": self._runtime_surface,
            "runtime_capabilities": self._capabilities,
            "device_isolation": True,
            "principal_id": principal.id,
            "role": principal.role,
            "insecure_transport_warning": not secure,
        }
        if enrolled_token is not None:
            payload["device_token"] = enrolled_token
        return _http_json_response(payload, extra_headers=[("Cache-Control", "no-store")])

    def _bootstrap_ws_url(self, request: Any) -> str:
        headers = getattr(request, "headers", {}) or {}
        host = _safe_host_header(_case_insensitive_header(headers, "Host"))
        if not host:
            host = _host_for_url(self.config.host, self.config.port)
        proto = _case_insensitive_header(headers, "X-Forwarded-Proto")
        proto = proto.split(",", 1)[0].strip().lower()
        secure = proto in {"https", "wss"} or bool(self.config.ssl_certfile.strip())
        scheme = "wss" if secure else "ws"
        expected_path = _normalize_config_path(self.config.path)
        return f"{scheme}://{host}{expected_path}"

    # -- Session routes -----------------------------------------------------

    def _dispatch_session_routes(self, request: WsRequest, got: str) -> Response | None:
        m = re.match(r"^/api/sessions/([^/]+)/messages$", got)
        if m:
            return self._handle_session_messages(request, m.group(1))

        m = re.match(r"^/api/sessions/([^/]+)/webui-thread$", got)
        if m:
            return self._handle_webui_thread_get(request, m.group(1))

        m = re.match(r"^/api/sessions/([^/]+)/file-preview$", got)
        if m:
            return self._handle_file_preview(request, m.group(1))

        m = re.match(r"^/api/sessions/([^/]+)/automations$", got)
        if m:
            return self._handle_session_automations(request, m.group(1))

        m = re.match(r"^/api/sessions/([^/]+)/delete$", got)
        if m:
            return self._handle_session_delete(request, m.group(1))

        return None

    def _handle_sessions_list(self, request: WsRequest) -> Response:
        principal = self._principal_for_request(request)
        if principal is None:
            return _http_error(401, "Unauthorized")
        session_manager = self._sessions_for(principal)
        if session_manager is None:
            return _http_error(503, "session manager unavailable")
        sessions = list_webui_sessions(session_manager)
        from nanobot.session.webui_turns import websocket_turn_wall_started_at

        cleaned = []
        for s in sessions:
            key = s.get("key")
            if not (isinstance(key, str) and key.startswith("websocket:")):
                continue
            chat_id = key.split(":", 1)[1]
            if bool(getattr(self.config, "device_isolation", False)) and not principal_can_access_chat(
                principal, chat_id
            ):
                continue
            row = {k: v for k, v in s.items() if k != "path"}
            started_at = websocket_turn_wall_started_at(chat_id)
            if started_at is not None:
                row["run_started_at"] = started_at
            scope = self._workspaces_for(principal).scope_for_session_key(key)
            row["workspace_scope"] = scope.payload()
            cleaned.append(row)
        return _http_json_response({"sessions": cleaned})

    def _handle_session_messages(self, request: WsRequest, key: str) -> Response:
        if self._principal_for_request(request) is None:
            return _http_error(401, "Unauthorized")
        decoded_key = _decode_api_key(key)
        if decoded_key is None:
            return _http_error(400, "invalid session key")
        authorized = self._authorized_session(request, decoded_key)
        if authorized is None:
            return _http_error(404, "session not found")
        _principal, session_manager, _workspaces = authorized
        if session_manager is None:
            return _http_error(503, "session manager unavailable")
        data = session_manager.read_session_file(decoded_key)
        if data is None:
            return _http_error(404, "session not found")
        messages = data.get("messages")
        if isinstance(messages, list):
            scrub_subagent_messages_for_channel(messages)
        self.media.augment_media_urls(data)
        return _http_json_response(data)

    def _handle_webui_thread_get(self, request: WsRequest, key: str) -> Response:
        if self._principal_for_request(request) is None:
            return _http_error(401, "Unauthorized")
        decoded_key = _decode_api_key(key)
        if decoded_key is None:
            return _http_error(400, "invalid session key")
        authorized = self._authorized_session(request, decoded_key)
        if authorized is None:
            return _http_error(404, "session not found")
        _principal, session_manager, workspaces = authorized
        scope = workspaces.scope_for_session_key(decoded_key)
        session_messages: list[dict[str, Any]] | None = None
        if session_manager is not None:
            session_data = session_manager.read_session_file(decoded_key)
            raw_messages = session_data.get("messages") if isinstance(session_data, dict) else None
            if isinstance(raw_messages, list):
                session_messages = [m for m in raw_messages if isinstance(m, dict)]
        query = _parse_query(request.path)
        raw_limit = _query_first(query, "limit")
        limit: int | None = None
        if raw_limit is not None and raw_limit.strip():
            try:
                limit = int(raw_limit)
            except ValueError:
                return _http_error(400, "invalid limit")
        direction = _query_first(query, "direction")
        if direction is not None and direction not in {"latest"}:
            return _http_error(400, "invalid direction")
        before = _query_first(query, "before")
        data = build_webui_thread_response(
            decoded_key,
            augment_user_media=self.media.augment_transcript_media,
            augment_assistant_media=self.media.augment_transcript_media,
            augment_assistant_text=lambda text: self.media.rewrite_local_markdown_images(
                text,
                workspace_path=scope.project_path,
            ),
            session_messages=session_messages,
            limit=limit,
            direction=direction,
            before=before,
        )
        if data is None:
            return _http_error(404, "webui thread not found")
        data["workspace_scope"] = scope.payload()
        return _http_json_response(data)

    def _handle_file_preview(self, request: WsRequest, key: str) -> Response:
        if self._principal_for_request(request) is None:
            return _http_error(401, "Unauthorized")
        decoded_key = _decode_api_key(key)
        if decoded_key is None:
            return _http_error(400, "invalid session key")
        authorized = self._authorized_session(request, decoded_key)
        if authorized is None:
            return _http_error(404, "session not found")
        _principal, _session_manager, workspaces = authorized
        path = _query_first(_parse_query(request.path), "path")
        try:
            payload = file_preview_payload(
                path,
                scope=workspaces.scope_for_session_key(decoded_key),
            )
        except WebUIFilePreviewError as e:
            return _http_error(e.status, e.message)
        return _http_json_response(payload)

    def _handle_session_automations(self, request: WsRequest, key: str) -> Response:
        if self._principal_for_request(request) is None:
            return _http_error(401, "Unauthorized")
        decoded_key = _decode_api_key(key)
        if decoded_key is None:
            return _http_error(400, "invalid session key")
        authorized = self._authorized_session(request, decoded_key)
        if authorized is None:
            return _http_error(404, "session not found")
        principal, _session_manager, _workspaces = authorized
        return _http_json_response(
            session_automations_payload(self._cron_for(principal), decoded_key)
        )

    def _handle_session_delete(self, request: WsRequest, key: str) -> Response:
        if self._principal_for_request(request) is None:
            return _http_error(401, "Unauthorized")
        decoded_key = _decode_api_key(key)
        if decoded_key is None:
            return _http_error(400, "invalid session key")
        authorized = self._authorized_session(request, decoded_key)
        if authorized is None:
            return _http_error(404, "session not found")
        _principal, session_manager, _workspaces = authorized
        if session_manager is None:
            return _http_error(503, "session manager unavailable")
        deleted = session_manager.delete_session(decoded_key)
        delete_webui_thread(decoded_key)
        return _http_json_response({"deleted": bool(deleted)})

    # -- Media routes -------------------------------------------------------

    def _dispatch_media_routes(self, request: WsRequest, got: str) -> Response | None:
        m = re.match(r"^/api/media/([A-Za-z0-9_-]+)/([A-Za-z0-9_-]+)$", got)
        if m:
            return self._handle_media_fetch(m.group(1), m.group(2), request)
        return None

    def _handle_media_fetch(
        self, sig: str, payload: str, request: WsRequest | None = None
    ) -> Response:
        return self.media.serve_signed_media(
            sig,
            payload,
            request=request,
        )

    # -- Misc routes --------------------------------------------------------

    def _dispatch_misc_routes(
        self, connection: Any, request: WsRequest, got: str
    ) -> Response | None:
        if got == "/api/research-flow/canvas":
            return self._handle_canvas_information_flow(request)
        if got == "/api/research-flow/feishu":
            return self._handle_feishu_information_flow(request)
        if got == "/api/sessions":
            return self._handle_sessions_list(request)
        if got == "/api/commands":
            return self._handle_commands(request)
        if got == "/api/workspaces":
            return self._handle_workspaces(connection, request)
        if got == "/api/webui/skills":
            return self._handle_webui_skills(request)
        m = re.match(r"^/api/webui/skills/([^/]+)$", got)
        if m:
            return self._handle_webui_skill_detail(request, m.group(1))
        if got == "/api/webui/sidebar-state":
            return self._handle_webui_sidebar_state(request)
        if got == "/api/webui/sidebar-state/update":
            return self._handle_webui_sidebar_state_update(request)
        return None

    def _handle_canvas_information_flow(self, request: WsRequest) -> Response:
        """Expose connected Canvas updates without ever sending its token to the UI."""
        if self._principal_for_request(request) is None:
            return _http_error(401, "Unauthorized")
        if bool(getattr(self.config, "device_isolation", False)):
            principal = self._principal_for_request(request)
            if principal is not None and not principal.is_admin:
                return _http_error(403, "Canvas information flow is unavailable for isolated devices")
        from nanobot.webui.canvas_flow import CanvasFlowError, canvas_information_flow_payload

        try:
            return _http_json_response(canvas_information_flow_payload())
        except CanvasFlowError as exc:
            return _http_error(exc.status, exc.message)

    def _handle_feishu_information_flow(self, request: WsRequest) -> Response:
        """Expose locally persisted Feishu bot conversations to the WebUI."""
        principal = self._principal_for_request(request)
        if principal is None:
            return _http_error(401, "Unauthorized")
        session_manager = self._sessions_for(principal)
        if session_manager is None:
            return _http_error(503, "Session manager unavailable")
        from nanobot.webui.feishu_flow import feishu_information_flow_payload

        return _http_json_response(feishu_information_flow_payload(session_manager))

    def _handle_commands(self, request: WsRequest) -> Response:
        if not self.check_api_token(request):
            return _http_error(401, "Unauthorized")
        return _http_json_response({"commands": builtin_command_palette()})

    def _handle_workspaces(self, connection: Any, request: WsRequest) -> Response:
        principal = self._principal_for_request(request)
        if principal is None:
            return _http_error(401, "Unauthorized")
        return _http_json_response(
            self._workspaces_for(principal).payload(
                controls_available=(
                    self.workspace_controls_available(connection) and principal.is_admin
                )
            )
        )

    def _handle_webui_skills(self, request: WsRequest) -> Response:
        principal = self._principal_for_request(request)
        if principal is None:
            return _http_error(401, "Unauthorized")
        workspace_path = (
            self.device_runtimes.workspace_path(principal)
            if self.device_runtimes is not None and not principal.is_admin
            else self.skills_workspace_path
        )
        return _http_json_response(
            webui_skills_payload(
                workspace_path,
                disabled_skills=self.disabled_skills,
            )
        )

    def _handle_webui_skill_detail(self, request: WsRequest, raw_name: str) -> Response:
        principal = self._principal_for_request(request)
        if principal is None:
            return _http_error(401, "Unauthorized")
        from urllib.parse import unquote

        name = unquote(raw_name)
        if not name or "/" in name or "\\" in name:
            return _http_error(400, "invalid skill name")
        workspace_path = (
            self.device_runtimes.workspace_path(principal)
            if self.device_runtimes is not None and not principal.is_admin
            else self.skills_workspace_path
        )
        payload = webui_skill_detail_payload(
            workspace_path,
            name,
            disabled_skills=self.disabled_skills,
        )
        if payload is None:
            return _http_error(404, "skill not found")
        return _http_json_response(payload)

    def _handle_webui_sidebar_state(self, request: WsRequest) -> Response:
        principal = self._principal_for_request(request)
        if principal is None:
            return _http_error(401, "Unauthorized")
        return _http_json_response(read_webui_sidebar_state(self._webui_state_dir(principal)))

    def _handle_webui_sidebar_state_update(self, request: WsRequest) -> Response:
        principal = self._principal_for_request(request)
        if principal is None:
            return _http_error(401, "Unauthorized")
        query = _parse_query(request.path)
        raw_state = _query_first(query, "state")
        if raw_state is None:
            return _http_error(400, "missing state")
        try:
            decoded = json.loads(raw_state)
        except json.JSONDecodeError:
            return _http_error(400, "state must be JSON")
        if not isinstance(decoded, dict):
            return _http_error(400, "state must be an object")
        try:
            state = write_webui_sidebar_state(decoded, self._webui_state_dir(principal))
        except ValueError as e:
            return _http_error(400, str(e))
        except OSError:
            self._log.exception("failed to write webui sidebar state")
            return _http_error(500, "failed to write sidebar state")
        return _http_json_response(state)

    # -- Static file serving ------------------------------------------------

    def _serve_static(self, request_path: str) -> Response | None:
        assert self.static_dist_path is not None
        rel = request_path.lstrip("/")
        if not rel:
            rel = "index.html"
        if ".." in rel.split("/") or rel.startswith("/"):
            return _http_error(403, "Forbidden")
        candidate = (self.static_dist_path / rel).resolve()
        try:
            candidate.relative_to(self.static_dist_path)
        except ValueError:
            return _http_error(403, "Forbidden")
        if not candidate.is_file():
            index = self.static_dist_path / "index.html"
            if index.is_file():
                candidate = index
            else:
                return None
        try:
            body = candidate.read_bytes()
        except OSError as e:
            self._log.warning("static: failed to read {}: {}", candidate, e)
            return _http_error(500, "Internal Server Error")
        ctype, _ = mimetypes.guess_type(candidate.name)
        if ctype is None:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in {"application/javascript", "application/json"}:
            ctype = f"{ctype}; charset=utf-8"
        if candidate.name in _STATIC_NO_CACHE:
            cache = "no-cache"
        else:
            cache = "public, max-age=31536000, immutable"
        return _http_response(
            body,
            status=200,
            content_type=ctype,
            extra_headers=[("Cache-Control", cache)],
        )

def _is_websocket_channel_session_key(key: str) -> bool:
    return key.startswith("websocket:")
