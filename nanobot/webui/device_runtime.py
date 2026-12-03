"""Lazy, isolated Agent runtimes for authenticated browser devices."""

from __future__ import annotations

import asyncio
import shutil
import sys
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from loguru import logger

from nanobot.bus.events import InboundMessage, OutboundMessage
from nanobot.bus.queue import MessageBus
from nanobot.config.paths import get_data_dir
from nanobot.config.schema import (
    CustomSiteConfig,
    DiscourseSiteConfig,
    IntegrationsConfig,
    MCPServerConfig,
)
from nanobot.cron.service import CronService
from nanobot.session.manager import SessionManager
from nanobot.utils.helpers import ensure_dir, sync_workspace_templates
from nanobot.webui.devices import (
    LEGACY_OWNER_ID,
    DevicePrincipal,
    is_valid_device_id,
    principal_can_access_chat,
)
from nanobot.webui.personal_runtime import normalize_personal_runtime_config
from nanobot.webui.workspaces import WebUIWorkspaceController


@dataclass(slots=True)
class _DeviceRuntime:
    principal_id: str
    workspace: Path
    bus: MessageBus
    sessions: SessionManager
    cron: CronService
    agent: Any
    config_revision: int
    tasks: list[asyncio.Task[Any]] = field(default_factory=list)
    last_used_at: float = field(default_factory=time.monotonic)
    active_direct_calls: int = 0

    def busy(self) -> bool:
        active = getattr(self.agent, "_active_tasks", {})
        return (
            self.active_direct_calls > 0
            or self.bus.inbound_size > 0
            or self.bus.outbound_size > 0
            or any(not task.done() for tasks in active.values() for task in tasks)
        )


class DeviceRuntimeManager:
    """Own one workspace, memory, sessions, cron and tool runtime per device.

    Personal credentials live only in ``_personal_configs`` and in cloned
    in-memory runtime configuration. Device eviction drops both the runtime
    clone and all connected MCP processes; browser local storage remains the
    source of truth and resynchronizes on the next connection.
    """

    def __init__(
        self,
        *,
        config: Any,
        outbound_bus: MessageBus,
        legacy_sessions: SessionManager,
        legacy_cron: CronService,
        max_active: int = 8,
        idle_minutes: int = 30,
        data_root: Path | None = None,
        concurrency_gate: asyncio.Semaphore | None = None,
    ) -> None:
        self.config = config
        self.outbound_bus = outbound_bus
        self.legacy_sessions = legacy_sessions
        self.legacy_cron = legacy_cron
        self.max_active = max(1, int(max_active))
        self.idle_seconds = max(60.0, float(idle_minutes) * 60.0)
        self.data_root = data_root or (get_data_dir() / "devices")
        self.concurrency_gate = concurrency_gate
        self._personal_configs: dict[str, dict[str, Any]] = {}
        self._config_revisions: dict[str, int] = {}
        self._runtimes: dict[str, _DeviceRuntime] = {}
        self._sessions: dict[str, SessionManager] = {}
        self._crons: dict[str, CronService] = {}
        self._workspaces: dict[str, WebUIWorkspaceController] = {}
        self._lock = asyncio.Lock()
        self._cleanup_task: asyncio.Task[None] | None = None

    def _device_root(self, principal_id: str) -> Path:
        if not is_valid_device_id(principal_id):
            raise ValueError("invalid device principal")
        root = ensure_dir(self.data_root / principal_id)
        with suppress(OSError):
            root.chmod(0o700)
        return root

    def workspace_path(self, principal: DevicePrincipal) -> Path:
        if principal.is_admin:
            return Path(self.config.workspace_path)
        return ensure_dir(self._device_root(principal.id) / "workspace")

    def webui_state_dir(self, principal: DevicePrincipal) -> Path | None:
        if principal.is_admin:
            return None
        return ensure_dir(self._device_root(principal.id) / "webui")

    def cli_data_dir(self, principal: DevicePrincipal) -> Path | None:
        if principal.is_admin:
            return None
        return ensure_dir(self._device_root(principal.id) / "cli-apps")

    def usage_state_path(self, principal: DevicePrincipal) -> Path | None:
        if principal.is_admin:
            return None
        return self._device_root(principal.id) / "webui" / "token-usage.json"

    def session_manager(self, principal: DevicePrincipal) -> SessionManager:
        if principal.is_admin:
            return self.legacy_sessions
        manager = self._sessions.get(principal.id)
        if manager is None:
            manager = SessionManager(self.workspace_path(principal))
            self._sessions[principal.id] = manager
        return manager

    def cron_service(self, principal: DevicePrincipal) -> CronService:
        if principal.is_admin:
            return self.legacy_cron
        service = self._crons.get(principal.id)
        if service is None:
            service = CronService(self.workspace_path(principal) / "cron" / "jobs.json")
            service.on_job = self._cron_callback(principal)
            self._crons[principal.id] = service
        return service

    def workspace_controller(self, principal: DevicePrincipal) -> WebUIWorkspaceController:
        if principal.is_admin:
            raise ValueError("legacy workspace controller is owned by gateway services")
        controller = self._workspaces.get(principal.id)
        if controller is None:
            workspace = self.workspace_path(principal)
            controller = WebUIWorkspaceController(
                session_manager=self.session_manager(principal),
                default_workspace=workspace,
                default_restrict_to_workspace=True,
                state_dir=self._device_root(principal.id) / "webui",
            )
            self._workspaces[principal.id] = controller
        return controller

    def personal_config(self, principal: DevicePrincipal) -> dict[str, Any]:
        if principal.is_admin:
            return {}
        return self._personal_configs.get(
            principal.id,
            normalize_personal_runtime_config({}),
        )

    async def update_personal_config(
        self,
        principal: DevicePrincipal,
        raw: Any,
    ) -> dict[str, Any]:
        if principal.is_admin:
            raise PermissionError("administrator uses server configuration")
        normalized = normalize_personal_runtime_config(raw)
        async with self._lock:
            changed = self._personal_configs.get(principal.id) != normalized
            self._personal_configs[principal.id] = normalized
            if changed:
                self._config_revisions[principal.id] = (
                    self._config_revisions.get(principal.id, 0) + 1
                )
            runtime = self._runtimes.get(principal.id)
            # Integrations resolve request-local data immediately. MCP servers
            # are constructed at loop startup, so recycle an idle runtime after
            # a changed snapshot; a busy turn keeps its immutable snapshot.
            if changed and runtime is not None and not runtime.busy():
                await self._stop_runtime_locked(principal.id)
        return self.public_config_status(normalized)

    async def mcp_settings_action(
        self,
        principal: DevicePrincipal,
        action: str | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        """Apply an MCP action without touching the administrator's config."""

        if principal.is_admin:
            raise PermissionError("administrator uses server configuration")
        from nanobot.webui.mcp_presets_api import personal_mcp_settings_action

        current = self.personal_config(principal)
        current_servers = current.get("mcp_servers", {})
        action_servers = (
            {
                name: cfg.model_dump(mode="json", by_alias=True)
                for name, cfg in self._scoped_mcp_servers(
                    principal,
                    current_servers,
                ).items()
            }
            if action == "test"
            else current_servers
        )
        payload, servers = await personal_mcp_settings_action(
            action,
            query,
            action_servers,
        )
        if action not in {None, "test"}:
            updated = dict(current)
            updated["mcp_servers"] = servers
            await self.update_personal_config(principal, updated)
        return payload

    @staticmethod
    def public_config_status(config: dict[str, Any]) -> dict[str, Any]:
        integrations = config.get("integrations", {})
        canvas = integrations.get("canvas", {})
        github = integrations.get("github", {})
        piazza = integrations.get("piazza", {})
        return {
            "configured": {
                "canvas": bool(canvas.get("token")),
                "github": bool(github.get("token")),
                "piazza": bool(piazza.get("session_cookie")),
                "discourse": sum(
                    1 for row in integrations.get("discourse_sites", []) if row.get("session_cookie")
                ),
                "custom_sites": sum(
                    1 for row in integrations.get("custom_sites", []) if row.get("auth_value")
                ),
                "web_search": bool(config.get("web_search", {}).get("api_key")),
                "mcp_servers": len(config.get("mcp_servers", {})),
            }
        }

    def _scoped_mcp_servers(
        self,
        principal: DevicePrincipal,
        raw_servers: Any,
    ) -> dict[str, MCPServerConfig]:
        mcp_root = ensure_dir(self._device_root(principal.id) / "mcp")
        scoped: dict[str, MCPServerConfig] = {}
        if not isinstance(raw_servers, dict):
            return scoped
        for name, value in raw_servers.items():
            server = MCPServerConfig.model_validate(value)
            if server.command:
                server_root = ensure_dir(mcp_root / name)
                server_home = ensure_dir(server_root / "home")
                server.env = {
                    **server.env,
                    "HOME": str(server_home),
                    "XDG_CONFIG_HOME": str(ensure_dir(server_home / ".config")),
                    "XDG_CACHE_HOME": str(ensure_dir(server_home / ".cache")),
                    "XDG_STATE_HOME": str(ensure_dir(server_home / ".local" / "state")),
                    "XDG_DATA_HOME": str(ensure_dir(server_home / ".local" / "share")),
                }
                server.cwd = str(server_root)
            scoped[name] = server
        return scoped

    def _runtime_config(self, principal: DevicePrincipal) -> Any:
        clone = self.config.model_copy(deep=True)
        clone.agents.defaults.workspace = str(self.workspace_path(principal))
        clone.agents.defaults.unified_session = False
        clone.tools.restrict_to_workspace = True
        clone.tools.webui_allow_local_service_access = False
        clone.tools.exec.allowed_env_keys = []
        clone.tools.exec.path_prepend = ""
        clone.tools.exec.path_append = ""
        clone.tools.web.proxy = None
        clone.tools.browser.user_data_dir = str(
            ensure_dir(self._device_root(principal.id) / "browser-profile")
        )
        clone.tools.browser.screenshot_dir = str(
            ensure_dir(self.workspace_path(principal) / ".nanobot-media")
        )
        if sys.platform.startswith("linux") and shutil.which("bwrap"):
            clone.tools.exec.sandbox = "bwrap-private"
        personal = self.personal_config(principal)
        raw_integrations = personal.get("integrations", {})
        clone.tools.integrations = IntegrationsConfig(
            canvas=raw_integrations.get("canvas", {}),
            github=raw_integrations.get("github", {}),
            piazza=raw_integrations.get("piazza", {}),
            discourse_sites=[
                DiscourseSiteConfig.model_validate(row)
                for row in raw_integrations.get("discourse_sites", [])
            ],
            custom_sites=[
                CustomSiteConfig.model_validate(row)
                for row in raw_integrations.get("custom_sites", [])
            ],
        )
        search = personal.get("web_search", {})
        if search:
            clone.tools.web.search.provider = str(search.get("provider") or "duckduckgo")
            clone.tools.web.search.api_key = str(search.get("api_key") or "")
            clone.tools.web.search.base_url = str(search.get("base_url") or "")
            clone.tools.web.search.max_results = int(search.get("max_results") or 5)
            clone.tools.web.search.timeout = int(search.get("timeout") or 10)
            clone.tools.web.fetch.use_jina_reader = bool(search.get("use_jina_reader", True))
        clone.tools.mcp_servers = self._scoped_mcp_servers(
            principal,
            personal.get("mcp_servers", {}),
        )
        return clone

    async def _create_runtime_locked(self, principal: DevicePrincipal) -> _DeviceRuntime:
        await self._evict_for_capacity_locked(exclude=principal.id)
        from nanobot.agent.loop import AgentLoop
        from nanobot.agent.tools.message import MessageTool
        from nanobot.bus.runtime_events import RuntimeEventBus
        from nanobot.providers.factory import build_provider_snapshot, load_provider_snapshot
        from nanobot.session.webui_turns import WebuiTurnCoordinator
        from nanobot.webui.token_usage import TokenUsageHook

        config = self._runtime_config(principal)
        workspace = self.workspace_path(principal)
        sync_workspace_templates(workspace, silent=True)
        bus = MessageBus()
        sessions = self.session_manager(principal)
        cron = self.cron_service(principal)
        runtime_events = RuntimeEventBus()
        snapshot = build_provider_snapshot(config)
        agent = AgentLoop.from_config(
            config,
            bus,
            provider=snapshot.provider,
            model=snapshot.model,
            context_window_tokens=snapshot.context_window_tokens,
            cron_service=cron,
            session_manager=sessions,
            provider_snapshot_loader=load_provider_snapshot,
            runtime_events=runtime_events,
            provider_signature=snapshot.signature,
            hooks=[
                TokenUsageHook(
                    timezone_name=config.agents.defaults.timezone,
                    state_path=self.usage_state_path(principal),
                )
            ],
            concurrency_gate=self.concurrency_gate,
            personal_runtime=True,
        )
        WebuiTurnCoordinator(
            bus=bus,
            sessions=sessions,
            schedule_background=agent._schedule_background,
        ).subscribe(runtime_events)
        message_tool = agent.tools.get("message")
        if isinstance(message_tool, MessageTool):
            message_tool.set_send_callback(bus.publish_outbound)

        runtime = _DeviceRuntime(
            principal_id=principal.id,
            workspace=workspace,
            bus=bus,
            sessions=sessions,
            cron=cron,
            agent=agent,
            config_revision=self._config_revisions.get(principal.id, 0),
        )
        if not getattr(cron, "_running", False):
            await cron.start()
        runtime.tasks = [
            asyncio.create_task(agent.run(), name=f"device-agent:{principal.id}"),
            asyncio.create_task(
                self._bridge_outbound(runtime),
                name=f"device-outbound:{principal.id}",
            ),
        ]
        self._runtimes[principal.id] = runtime
        if self._cleanup_task is None or self._cleanup_task.done():
            self._cleanup_task = asyncio.create_task(
                self._cleanup_loop(), name="device-runtime-cleanup"
            )
        logger.info("Started isolated WebUI runtime for device {}", principal.id)
        return runtime

    def _cron_callback(self, principal: DevicePrincipal) -> Any:
        async def on_job(job: Any) -> str | None:
            channel = "websocket"
            chat_id = job.payload.to or "direct"
            if not principal_can_access_chat(principal, chat_id):
                logger.warning(
                    "Skipped isolated cron job {} with invalid target {}",
                    job.id,
                    chat_id,
                )
                return None
            async with self._lock:
                runtime = self._runtimes.get(principal.id)
                current_revision = self._config_revisions.get(principal.id, 0)
                if (
                    runtime is not None
                    and runtime.config_revision != current_revision
                    and not runtime.busy()
                ):
                    await self._stop_runtime_locked(principal.id)
                    runtime = None
                if runtime is None:
                    runtime = await self._create_runtime_locked(principal)
                runtime.last_used_at = time.monotonic()
                runtime.active_direct_calls += 1
            try:
                response = await runtime.agent.process_direct(
                    "The scheduled time has arrived. Send this reminder briefly and naturally:\n\n"
                    + job.payload.message,
                    session_key=job.payload.session_key or f"cron:{job.id}",
                    channel=channel,
                    chat_id=chat_id,
                    runtime_context={
                        "principal_id": runtime.principal_id,
                        "personal_runtime_config": self._personal_configs.get(
                            runtime.principal_id,
                            normalize_personal_runtime_config({}),
                        ),
                    },
                )
                content = response.content if response else ""
                if job.payload.deliver and content:
                    await runtime.bus.publish_outbound(
                        OutboundMessage(channel=channel, chat_id=chat_id, content=content)
                    )
                return content or None
            finally:
                runtime.active_direct_calls = max(0, runtime.active_direct_calls - 1)
                runtime.last_used_at = time.monotonic()

        return on_job

    async def _bridge_outbound(self, runtime: _DeviceRuntime) -> None:
        while True:
            message = await runtime.bus.consume_outbound()
            await self.outbound_bus.publish_outbound(message)

    async def publish_inbound(
        self,
        principal: DevicePrincipal,
        message: InboundMessage,
    ) -> None:
        if principal.is_admin:
            await self.outbound_bus.publish_inbound(message)
            return
        async with self._lock:
            runtime = self._runtimes.get(principal.id)
            current_revision = self._config_revisions.get(principal.id, 0)
            if (
                runtime is not None
                and runtime.config_revision != current_revision
                and not runtime.busy()
            ):
                await self._stop_runtime_locked(principal.id)
                runtime = None
            if runtime is None:
                runtime = await self._create_runtime_locked(principal)
            runtime.last_used_at = time.monotonic()
            message.runtime_context = {
                "principal_id": principal.id,
                "personal_runtime_config": self.personal_config(principal),
            }
            await runtime.bus.publish_inbound(message)

    async def _evict_for_capacity_locked(self, *, exclude: str) -> None:
        while len(self._runtimes) >= self.max_active:
            candidates = [
                runtime
                for key, runtime in self._runtimes.items()
                if key != exclude and not runtime.busy()
            ]
            if not candidates:
                raise RuntimeError("all device runtimes are busy")
            victim = min(candidates, key=lambda runtime: runtime.last_used_at)
            await self._stop_runtime_locked(victim.principal_id)

    async def _cleanup_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(min(60.0, self.idle_seconds))
                cutoff = time.monotonic() - self.idle_seconds
                async with self._lock:
                    stale = [
                        key
                        for key, runtime in self._runtimes.items()
                        if runtime.last_used_at <= cutoff and not runtime.busy()
                    ]
                    for key in stale:
                        await self._stop_runtime_locked(key)
        except asyncio.CancelledError:
            raise

    async def start(self) -> None:
        """Resume persisted per-device schedulers without loading agent runtimes."""
        if not self.data_root.is_dir():
            return
        for root in sorted(self.data_root.iterdir()):
            if not root.is_dir() or not (root / "workspace" / "cron" / "jobs.json").is_file():
                continue
            if not is_valid_device_id(root.name):
                continue
            principal = DevicePrincipal(root.name, "user")
            try:
                service = self.cron_service(principal)
                if not getattr(service, "_running", False):
                    await service.start()
            except Exception:
                logger.exception(
                    "Failed to resume isolated cron service for device {}",
                    root.name,
                )

    async def _stop_runtime_locked(self, principal_id: str) -> None:
        runtime = self._runtimes.pop(principal_id, None)
        if runtime is None:
            return
        runtime.agent.stop()
        for task in runtime.tasks:
            task.cancel()
        for task in runtime.tasks:
            with suppress(asyncio.CancelledError, Exception):
                await task
        await runtime.agent.close_mcp()
        from nanobot.agent.tools.browser import close_browser_session

        await close_browser_session(self._device_root(principal_id) / "browser-profile")
        runtime.sessions.flush_all()
        logger.info("Stopped isolated WebUI runtime for device {}", principal_id)

    async def stop(self) -> None:
        if self._cleanup_task is not None:
            self._cleanup_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._cleanup_task
            self._cleanup_task = None
        async with self._lock:
            for key in list(self._runtimes):
                await self._stop_runtime_locked(key)
        for cron in self._crons.values():
            cron.stop()
        self._personal_configs.clear()
        self._config_revisions.clear()

    @property
    def active_runtime_count(self) -> int:
        return len(self._runtimes)

    @property
    def legacy_owner_id(self) -> str:
        return LEGACY_OWNER_ID
