"""Isolated gateway mode: shared HTTP/WebSocket port, no personal-agent routes."""
from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import time
from collections import defaultdict, deque
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from nanobot.builder.generator import AppGenerator
from nanobot.builder.store import BuilderError, BuilderStore
from nanobot.config.schema import BuilderConfig
from nanobot.webui.devices import DeviceRegistry
from nanobot.webui.gateway_tokens import GatewayTokenStore
from nanobot.webui.http_utils import http_error, http_json_response, http_response

COOKIE = "studycraft_device"
HOST_CSP = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"


class BuilderServer:
    def __init__(self, config: BuilderConfig, generator=None, static_dir: Path | None = None) -> None:
        self.config = config
        self.store = BuilderStore(config.data_dir / "studycraft.sqlite3")
        self.devices = DeviceRegistry(config.data_dir / "devices.json")
        self.tokens = GatewayTokenStore()
        self.generator = generator or AppGenerator(config)
        self.static_dir = (static_dir or Path(__file__).parents[1] / "web" / "dist").resolve()
        self.connections: dict[str, set] = defaultdict(set)
        self.tasks: dict[str, asyncio.Task] = {}
        self.enrollments: deque[float] = deque()

    def origin_allowed(self, request, *, required=False) -> bool:
        origin = request.headers.get("Origin")
        if not origin:
            return not required
        if self.config.public_origin:
            return origin == self.config.public_origin.rstrip("/")
        # Local development only. Public deployments must explicitly set an HTTPS origin.
        parsed = urlsplit(origin)
        return parsed.scheme in {"http", "https"} and parsed.hostname in {"127.0.0.1", "localhost", "::1"} and parsed.netloc == request.headers.get("Host")

    async def process_request(self, connection, request):
        path = urlsplit(request.path).path
        if path == "/health":
            return http_json_response({"ok": True, "service": "studycraft"})
        if path == "/webui/bootstrap":
            if not self.origin_allowed(request) or request.headers.get("Sec-Fetch-Site") == "cross-site" or request.headers.get("Sec-Fetch-Dest", "empty") not in {"empty", ""}:
                return http_error(403, "Forbidden origin")
            try:
                cookies = SimpleCookie(request.headers.get("Cookie", ""))
                credential = cookies[COOKIE].value if COOKIE in cookies else None
            except Exception:
                credential = None
            principal = self.devices.authenticate(credential)
            extra = [("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")]
            if not principal:
                clock = time.monotonic()
                while self.enrollments and self.enrollments[0] < clock - 3600:
                    self.enrollments.popleft()
                if len(self.enrollments) >= 100:
                    return http_error(429, "Too many new visitors; try later")
                try:
                    principal, credential = self.devices.enroll()
                except RuntimeError:
                    return http_error(429, "Visitor capacity reached")
                self.enrollments.append(clock)
            # Renew the anonymous identity on visits so active students retain access.
            secure = "; Secure" if self.config.public_origin.startswith("https://") else ""
            extra.append(("Set-Cookie", f"{COOKIE}={credential}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000{secure}"))
            if not self.tokens.can_issue():
                return http_error(429, "Too many connections")
            token = self.tokens.issue_token(60, principal=principal)
            return http_json_response({"token": token, "model": self.config.model,
                                       "model_configured": bool(self.config.deepseek_api_key), "owner_id": principal.id}, extra_headers=extra)
        if path == "/ws":
            if not self.origin_allowed(request, required=True):
                return http_error(403, "Forbidden origin")
            token = parse_qs(urlsplit(request.path).query).get('token', [''])[0]
            grant = self.tokens.take_issued_grant_if_valid(token)
            if not grant or grant.principal.is_admin:
                return http_error(401, "Invalid or expired connection token")
            connection.studycraft_owner = grant.principal.id
            return None
        if path.startswith(("/api/", "/auth/", "/webui/")):
            return http_error(404)
        relative = unquote(path).lstrip('/') or "studycraft.html"
        if relative == "index.html":
            relative = "studycraft.html"
        target = (self.static_dir / relative).resolve()
        if not target.is_relative_to(self.static_dir) or not target.is_file():
            return http_error(404)
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        return http_response(target.read_bytes(), content_type=content_type, extra_headers=[
            ("Content-Security-Policy", HOST_CSP), ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-cache"),
            ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
        ])

    async def send(self, connection, payload: dict) -> None:
        try:
            await connection.send(json.dumps(payload, ensure_ascii=False))
        except ConnectionClosed:
            pass

    async def broadcast(self, owner: str, payload: dict) -> None:
        await asyncio.gather(*(self.send(c, payload) for c in tuple(self.connections[owner])))

    async def handler(self, connection) -> None:
        owner = connection.studycraft_owner
        self.connections[owner].add(connection)
        try:
            await self.send(connection, {"type": "builder.ready"})
            async for raw in connection:
                request_id = None
                try:
                    payload = json.loads(raw)
                    if not isinstance(payload, dict):
                        raise BuilderError("请求必须是 JSON 对象。")
                    request_id = payload.get('request_id')
                    if not isinstance(request_id, str) or not 1 <= len(request_id) <= 80:
                        raise BuilderError("缺少有效的请求标识。")
                    result = await self.dispatch(owner, payload)
                    await self.send(connection, {"type": "builder.result", "request_id": request_id, "data": result})
                except BuilderError as exc:
                    await self.send(connection, {"type": "builder.error", "request_id": request_id, "code": exc.code, "message": str(exc)})
                except (ValueError, TypeError, KeyError):
                    await self.send(connection, {"type": "builder.error", "request_id": request_id, "code": "invalid_request", "message": "请求格式不正确，请刷新后重试。"})
                except Exception as exc:
                    logging.error("Builder request failed: %s", type(exc).__name__)
                    await self.send(connection, {"type": "builder.error", "request_id": request_id, "code": "internal_error", "message": "暂时无法完成操作，请重试。"})
        except ConnectionClosed:
            pass
        finally:
            self.connections[owner].discard(connection)
            if not self.connections[owner]:
                self.connections.pop(owner, None)

    @staticmethod
    def field(payload: dict, name: str, max_length: int = 80) -> str:
        value = payload.get(name)
        if not isinstance(value, str) or not value.strip() or len(value) > max_length:
            raise BuilderError(f"{name} 不能为空且不能超过 {max_length} 个字符。")
        return value.strip()

    async def dispatch(self, owner: str, payload: dict) -> dict | list:
        kind = payload.get('type')
        if kind == 'builder.projects.list':
            return self.store.list_projects(owner)
        if kind == 'builder.projects.create':
            return self.store.create_project(owner, self.field(payload, 'title'))
        project_id = self.field(payload, 'project_id')
        self.store.project(owner, project_id)
        if kind == 'builder.projects.get':
            return self.store.snapshot(owner, project_id)
        if kind == 'builder.state.load':
            return self.store.load_state(owner, project_id)
        if kind == 'builder.state.save':
            return self.store.save_state(owner, project_id, payload.get('data'), payload.get('version'))
        if kind == 'builder.revisions.restore':
            result = self.store.restore(owner, project_id, self.field(payload, 'revision_id'))
            await self.broadcast(owner, {"type": "builder.project.updated", "project_id": project_id})
            return result
        if kind == 'builder.generate':
            prompt = self.field(payload, 'prompt', 6000)
            previous = self.store.previous_request(owner, payload['request_id'])
            if previous:
                if previous['project_id'] != project_id or previous['prompt'] != prompt:
                    raise BuilderError("重复请求标识不匹配。", "conflict")
                return {"run_id": previous['id'], "status": previous['status']}
            if not self.config.deepseek_api_key:
                raise BuilderError("服务器尚未配置 DeepSeek Key，请联系部署者。", "not_configured")
            if self.store.monthly_model_cost() + 0.25 > self.config.monthly_model_budget_usd:
                raise BuilderError("本月生成预算已用完，已有学习工具仍可继续使用。", "limit")
            if len(self.tasks) >= self.config.max_concurrent:
                raise BuilderError("当前生成任务较多，请稍后重试。", "busy")
            run = self.store.begin_run(owner, project_id, payload['request_id'], prompt,
                                       self.config.per_owner_daily_limit, self.config.global_daily_limit)
            task = asyncio.create_task(self.generate(owner, project_id, run['id']))
            self.tasks[run['id']] = task
            task.add_done_callback(lambda _: self.tasks.pop(run['id'], None))
            return {"run_id": run['id'], "status": "running"}
        raise BuilderError("不支持这个操作。")

    async def generate(self, owner: str, project_id: str, run_id: str) -> None:
        async def emit(kind: str, data: dict) -> None:
            await self.broadcast(owner, {"type": f"builder.generation.{kind}", "project_id": project_id, "run_id": run_id, **data})
        try:
            snapshot = self.store.snapshot(owner, project_id)
            artifact, usage = await self.generator.generate(snapshot, emit)
            self.store.finish_run(run_id, artifact, usage)
            await emit('completed', {})
        except asyncio.CancelledError:
            self.store.fail_run(run_id, "服务已重新启动，本次生成未完成。请重试。", 'interrupted')
            raise
        except TimeoutError:
            message = "生成超时，上一版已保留。请缩小需求后重试。"
            self.store.fail_run(run_id, message)
            await emit('failed', {"message": message})
        except Exception as exc:
            logging.error("Generation %s failed: %s", run_id, type(exc).__name__)
            message = str(exc) if isinstance(exc, BuilderError) else "模型服务暂时不可用，请检查额度或稍后重试。上一版已保留。"
            self.store.fail_run(run_id, message)
            await emit('failed', {"message": message})

    async def close(self) -> None:
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.store.close()


async def run_builder(config: BuilderConfig) -> None:
    app = BuilderServer(config)
    try:
        async with serve(app.handler, config.host, config.port, process_request=app.process_request,
                         max_size=160_000, ping_interval=20, ping_timeout=20, compression=None):
            print(f"StudyCraft listening on http://{config.host}:{config.port}", flush=True)
            await asyncio.Future()
    finally:
        await app.close()
