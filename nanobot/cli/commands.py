"""Operational command-line interface for the WebUI/Feishu product."""

from __future__ import annotations

import asyncio
import os
import sys
from contextlib import suppress
from pathlib import Path
from typing import Any

import typer
from loguru import logger
from rich.console import Console
from rich.table import Table

from nanobot import __logo__, __version__
from nanobot.config.paths import is_default_workspace
from nanobot.config.schema import Config
from nanobot.utils.helpers import sync_workspace_templates

app = typer.Typer(
    name="nanobot",
    context_settings={"help_option_names": ["-h", "--help"]},
    help=f"{__logo__} nanobot - WebUI and Feishu learning assistant",
    no_args_is_help=True,
)
console = Console()


def _configure_logging(verbose: bool) -> None:
    logger.remove()
    logger.add(
        sys.stderr,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <5}</level> | "
            "<cyan>{extra[channel]}</cyan> | "
            "<level>{message}</level>"
        ),
        level="DEBUG" if verbose else "INFO",
        colorize=None,
        filter=lambda record: record["extra"].setdefault("channel", "-") or True,
    )


_configure_logging(False)


def version_callback(value: bool) -> None:
    if value:
        console.print(f"{__logo__} nanobot v{__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        None, "--version", "-v", callback=version_callback, is_eager=True,
    ),
) -> None:
    """Run and configure the WebUI/Feishu gateway."""


def _config_path(value: str | None) -> Path | None:
    return Path(value).expanduser().resolve() if value else None


def _export_integration_env(config: Config) -> None:
    """Expose the configured GitHub token to subprocess-based tools."""
    token = (config.tools.integrations.github.token or "").strip()
    if token and not os.environ.get("GH_TOKEN") and not os.environ.get("GITHUB_TOKEN"):
        os.environ["GH_TOKEN"] = token


def _load_runtime_config(
    config_path: str | None = None,
    workspace: str | None = None,
) -> Config:
    """Load the selected config while allowing an unconfigured DeepSeek key."""
    from nanobot.config.loader import load_config, resolve_config_env_vars, set_config_path

    path = _config_path(config_path)
    if path is not None:
        if not path.exists():
            console.print(f"[red]Config file not found: {path}[/red]")
            raise typer.Exit(1)
        set_config_path(path)
        console.print(f"[dim]Using config: {path}[/dim]")

    loaded = load_config(path)
    try:
        loaded = resolve_config_env_vars(loaded)
    except ValueError as exc:
        key = loaded.providers.deepseek.api_key
        if isinstance(key, str) and key.startswith("${") and key.endswith("}"):
            loaded.providers.deepseek.api_key = None
            logger.warning("DeepSeek API key environment reference is not set; settings mode enabled")
        else:
            console.print(f"[red]Error: {exc}[/red]")
            raise typer.Exit(1) from exc
    if workspace:
        loaded.agents.defaults.workspace = workspace
    _export_integration_env(loaded)
    return loaded


@app.command()
def onboard(
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
    config: str | None = typer.Option(None, "--config", "-c"),
    wizard: bool = typer.Option(False, "--wizard", help="Use the interactive wizard"),
) -> None:
    """Create or edit DeepSeek, WebUI and Feishu configuration."""
    from nanobot.config.loader import get_config_path, load_config, save_config, set_config_path

    path = _config_path(config) or get_config_path()
    set_config_path(path)
    loaded = load_config(path) if path.exists() else Config()
    if workspace:
        loaded.agents.defaults.workspace = workspace

    if wizard:
        from nanobot.cli.onboard import run_onboard

        result = run_onboard(initial_config=loaded)
        if not result.should_save:
            console.print("[yellow]Configuration discarded.[/yellow]")
            return
        loaded = result.config

    save_config(loaded, path)
    loaded.workspace_path.mkdir(parents=True, exist_ok=True)
    sync_workspace_templates(loaded.workspace_path)
    console.print(f"[green]✓[/green] Config: {path}")
    console.print(f"[green]✓[/green] Workspace: {loaded.workspace_path}")
    if not loaded.providers.deepseek.api_key:
        console.print("[yellow]DeepSeek is not configured yet. Add its API key in WebUI settings.[/yellow]")
    console.print(f"Start the product with [cyan]nanobot gateway --config {path}[/cyan]")


def _migrate_cron_store(config: Config) -> None:
    """Move the legacy global cron store into the default workspace once."""
    if not is_default_workspace(config.workspace_path):
        return
    from nanobot.config.paths import get_cron_dir

    old = get_cron_dir() / "jobs.json"
    new = config.workspace_path / "cron" / "jobs.json"
    if old.is_file() and not new.exists():
        import shutil

        new.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old), str(new))


async def _health_server(host: str, port: int) -> None:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            data = await asyncio.wait_for(reader.read(4096), timeout=5)
            request = data.split(b"\r\n", 1)[0].decode(errors="replace").split()
            ok = len(request) >= 2 and request[0] == "GET" and request[1] == "/health"
            body = '{"status":"ok"}' if ok else "Not Found"
            status = "200 OK" if ok else "404 Not Found"
            kind = "application/json" if ok else "text/plain"
            writer.write(
                (
                    f"HTTP/1.0 {status}\r\nContent-Type: {kind}\r\n"
                    f"Content-Length: {len(body.encode())}\r\n\r\n{body}"
                ).encode()
            )
            await writer.drain()
        except (asyncio.TimeoutError, ConnectionError):
            pass
        finally:
            writer.close()
            with suppress(Exception):
                await writer.wait_closed()

    server = await asyncio.start_server(handle, host, port)
    console.print(f"[green]✓[/green] Health: http://{host}:{port}/health")
    async with server:
        await server.serve_forever()


def _run_gateway(config: Config, *, port: int | None = None) -> None:
    """Run the agent, cron scheduler, WebUI and Feishu as one process."""
    from nanobot.agent.loop import AgentLoop
    from nanobot.agent.tools.message import MessageTool
    from nanobot.bus.events import OutboundMessage
    from nanobot.bus.queue import MessageBus
    from nanobot.bus.runtime_events import RuntimeEventBus
    from nanobot.channels.manager import ChannelManager
    from nanobot.channels.websocket import WebSocketConfig
    from nanobot.cron.service import CronService
    from nanobot.cron.types import CronJob, CronPayload, CronSchedule
    from nanobot.providers.factory import build_provider_snapshot, load_provider_snapshot
    from nanobot.session.manager import SessionManager
    from nanobot.session.webui_turns import WebuiTurnCoordinator
    from nanobot.webui.device_runtime import DeviceRuntimeManager
    from nanobot.webui.token_usage import TokenUsageHook, record_response_token_usage

    health_port = port if port is not None else config.gateway.port
    sync_workspace_templates(config.workspace_path)
    _migrate_cron_store(config)

    bus = MessageBus()
    runtime_events = RuntimeEventBus()
    snapshot = build_provider_snapshot(config)
    sessions = SessionManager(config.workspace_path)
    cron = CronService(config.workspace_path / "cron" / "jobs.json")
    max_requests = int(os.environ.get("NANOBOT_MAX_CONCURRENT_REQUESTS", "3"))
    shared_concurrency_gate = (
        asyncio.Semaphore(max_requests) if max_requests > 0 else None
    )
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
        hooks=[TokenUsageHook(timezone_name=config.agents.defaults.timezone)],
        concurrency_gate=shared_concurrency_gate,
    )
    WebuiTurnCoordinator(
        bus=bus,
        sessions=sessions,
        schedule_background=agent._schedule_background,
    ).subscribe(runtime_events)

    message_tool = agent.tools.get("message")
    if isinstance(message_tool, MessageTool):
        message_tool.set_send_callback(bus.publish_outbound)

    async def quiet(*_args: Any, **_kwargs: Any) -> None:
        return None

    async def on_cron_job(job: CronJob) -> str | None:
        if job.name == "dream":
            from nanobot.agent.memory import MemoryStore

            store = agent.context.memory
            response = None
            try:
                dream = store.build_dream_prompt()
                if dream is None:
                    return None
                prompt, cursor = dream
                response = await agent.process_direct(
                    prompt,
                    session_key=MemoryStore.dream_session_key(),
                    ephemeral=True,
                    tools=store.build_dream_tools(),
                    on_progress=quiet,
                )
                if MemoryStore.dream_run_completed(response):
                    store.set_last_dream_cursor(cursor)
            finally:
                record_response_token_usage(
                    response,
                    source="dream",
                    timezone_name=config.agents.defaults.timezone,
                )
                store.compact_history()
                MemoryStore.prune_dream_sessions(agent.sessions.sessions_dir)
            return None

        if job.name == "heartbeat":
            heartbeat = config.workspace_path / "HEARTBEAT.md"
            try:
                content = heartbeat.read_text(encoding="utf-8")
            except OSError:
                return None
            active = any(
                line.strip() and not line.lstrip().startswith(("#", "<!--"))
                for line in content.splitlines()
            )
            if not active:
                return None
            response = await agent.process_direct(
                "Review HEARTBEAT.md and briefly report active tasks:\n\n" + content,
                session_key="heartbeat",
                ephemeral=True,
                on_progress=quiet,
            )
            return response.content if response else None

        channel = job.payload.channel or "websocket"
        chat_id = job.payload.to or "direct"
        response = await agent.process_direct(
            "The scheduled time has arrived. Send this reminder briefly and naturally:\n\n"
            + job.payload.message,
            session_key=job.payload.session_key or f"cron:{job.id}",
            channel=channel,
            chat_id=chat_id,
            on_progress=quiet,
        )
        text = response.content if response else ""
        if job.payload.deliver and text and not (
            isinstance(message_tool, MessageTool) and message_tool._sent_in_turn
        ):
            await bus.publish_outbound(
                OutboundMessage(channel=channel, chat_id=chat_id, content=text)
            )
        return text or None

    cron.on_job = on_cron_job

    websocket_config = WebSocketConfig.model_validate(config.channels.websocket)
    device_runtimes = (
        DeviceRuntimeManager(
            config=config,
            outbound_bus=bus,
            legacy_sessions=sessions,
            legacy_cron=cron,
            max_active=websocket_config.max_active_device_runtimes,
            idle_minutes=websocket_config.device_runtime_idle_minutes,
            concurrency_gate=shared_concurrency_gate,
        )
        if websocket_config.device_isolation
        else None
    )

    channels = ChannelManager(
        config,
        bus,
        session_manager=sessions,
        cron_service=cron,
        webui_runtime_model_name=lambda: agent.model,
        webui_runtime_surface="browser",
        webui_device_runtimes=device_runtimes,
    )

    dream = config.agents.defaults.dream
    if dream.enabled:
        cron.register_system_job(
            CronJob(
                id="dream",
                name="dream",
                schedule=dream.build_schedule(config.agents.defaults.timezone),
                payload=CronPayload(kind="system_event"),
            )
        )
    heartbeat = config.gateway.heartbeat
    if heartbeat.enabled:
        cron.register_system_job(
            CronJob(
                id="heartbeat",
                name="heartbeat",
                schedule=CronSchedule(
                    kind="every",
                    every_ms=heartbeat.interval_s * 1000,
                    tz=config.agents.defaults.timezone,
                ),
                payload=CronPayload(kind="system_event"),
            )
        )

    configured = bool(config.providers.deepseek.api_key)
    provider_status = "configured" if configured else "settings-only"
    console.print(f"{__logo__} nanobot {__version__} · DeepSeek {provider_status}")
    console.print(f"[green]✓[/green] Channels: {', '.join(channels.enabled_channels)}")

    async def run() -> None:
        try:
            await cron.start()
            if device_runtimes is not None:
                await device_runtimes.start()
            await asyncio.gather(
                agent.run(),
                channels.start_all(),
                _health_server(config.gateway.host, health_port),
            )
        finally:
            agent.stop()
            cron.stop()
            await channels.stop_all()
            if device_runtimes is not None:
                await device_runtimes.stop()
            await agent.close_mcp()
            agent.sessions.flush_all()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        console.print("\nShutting down...")


@app.command()
def gateway(
    port: int | None = typer.Option(None, "--port", "-p", help="Health endpoint port"),
    workspace: str | None = typer.Option(None, "--workspace", "-w"),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
    config: str | None = typer.Option(None, "--config", "-c"),
    builder: bool = typer.Option(False, "--builder", help="Run the isolated StudyCraft application builder"),
) -> None:
    """Start the WebUI, Feishu and agent gateway."""
    _configure_logging(verbose)
    if builder:
        from nanobot.builder.server import run_builder
        from nanobot.config.schema import BuilderConfig

        asyncio.run(run_builder(BuilderConfig()))
        return
    _run_gateway(_load_runtime_config(config, workspace), port=port)


channels_app = typer.Typer(help="Inspect WebUI and Feishu channels")
app.add_typer(channels_app, name="channels")


@channels_app.command("status")
def channels_status(
    config: str | None = typer.Option(None, "--config", "-c"),
) -> None:
    """Show WebUI and Feishu channel status."""
    from nanobot.channels.registry import discover_all
    from nanobot.config.loader import load_config, set_config_path

    path = _config_path(config)
    if path:
        set_config_path(path)
    loaded = load_config(path)
    table = Table(title="Channel Status")
    table.add_column("Channel", style="cyan")
    table.add_column("Enabled")
    for name, channel_type in discover_all().items():
        section = getattr(loaded.channels, name)
        enabled = bool(section.get("enabled", False))
        table.add_row(channel_type.display_name, "[green]✓[/green]" if enabled else "[dim]✗[/dim]")
    console.print(table)


@app.command()
def status(
    config: str | None = typer.Option(None, "--config", "-c"),
) -> None:
    """Show configuration, workspace and DeepSeek readiness."""
    from nanobot.config.loader import get_config_path, load_config, set_config_path

    path = _config_path(config) or get_config_path()
    set_config_path(path)
    loaded = load_config(path)
    console.print(f"{__logo__} nanobot Status\n")
    console.print(f"Config: {path} {'[green]✓[/green]' if path.exists() else '[dim]not created[/dim]'}")
    console.print(
        f"Workspace: {loaded.workspace_path} "
        f"{'[green]✓[/green]' if loaded.workspace_path.exists() else '[dim]not created[/dim]'}"
    )
    console.print(f"Model: {loaded.resolve_preset().model}")
    console.print(
        "DeepSeek: "
        + ("[green]configured[/green]" if loaded.providers.deepseek.api_key else "[yellow]setup required[/yellow]")
    )
