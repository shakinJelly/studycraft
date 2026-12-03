# Repository Guide

## StudyCraft application mode

The user-authorized StudyCraft derivative adds a student-facing application builder.
Run it with `python -m nanobot gateway --builder`, and build its separate frontend with
`cd webui && bun run build:studycraft`. Its code is in `nanobot/builder/` and
`webui/src/studycraft/`. It reuses AgentRunner, the DeepSeek provider, device identities,
and gateway token utilities without exposing personal tools or administrator routes.
Builder settings are explicit in `BuilderConfig` in `nanobot/config/schema.py`.
The legacy gateway remains available without `--builder`; keep its wire protocol intact.
Never commit `.env`, `.studycraft`, generated student projects, or inherited private history.
New builder tests: `python -m pytest tests/builder -q` and
`cd webui && bun x vitest run src/studycraft`.

The remaining rules describe the retained upstream runtime.

This repository is a Python 3.12 + React/TypeScript learning assistant. Its supported product surface is intentionally narrow:

- Clients: browser WebUI/PWA and Capacitor Mobile.
- Channels: WebSocket and Feishu/Lark only.
- Chat provider: DeepSeek only (`deepseek-chat` by default).
- Integrations: Canvas, GitHub, authenticated custom sites, Piazza, Discourse, and Playwright.
- Runtime: Gateway, agent loop, tools, sessions, memory, pairing, cron, skills, and sub-agents.

Do not reintroduce the removed desktop app, Bridge, REST/OpenAI-compatible API, Python SDK facade, CLI chat, benchmark suite, other channels/providers, transcription, or image generation.

## Supported development environments

- Primary local environment: Apple Silicon macOS (MacBook M5), Python 3.12, uv, Bun, npm, and GitHub CLI.
- Production/container environment: Linux with Docker; bubblewrap is available in the image.
- Windows is not maintained.

Before starting a new code project or introducing a system dependency, explain the M5 macOS setup choices and let the user choose when alternatives materially differ.

## Commands

```bash
# Python
uv sync --locked --python 3.12 --extra dev --extra browser
uv run ruff check nanobot/
uv run pytest -q

# WebUI (Bun lockfile only)
cd webui
bun install --frozen-lockfile
bun run lint
bun run test
bun run build

# Mobile (npm lockfile)
cd mobile
npm ci
npm run build
npx cap sync

# Gateway
uv run nanobot gateway

# Deployment
NANOBOT_TOKEN_ISSUE_SECRET=replace-me docker compose -f deploy/docker/compose.yaml config
docker build -f deploy/docker/Dockerfile .
```

## Architecture

Messages enter through `nanobot/channels/websocket.py` or `nanobot/channels/feishu.py`, are published to the async bus, consumed by `AgentLoop`, and processed by `AgentRunner`. Responses travel back through the bus to the originating channel.

Important locations:

- Agent core: `nanobot/agent/loop.py`, `nanobot/agent/runner.py`
- Tools: `nanobot/agent/tools/`
- DeepSeek provider: `nanobot/providers/`
- Channels: `nanobot/channels/`
- Config and migration: `nanobot/config/schema.py`, `nanobot/config/loader.py`
- Sessions and memory: `nanobot/session/`, `nanobot/agent/memory.py`
- WebUI: `webui/`
- Mobile shell: `mobile/`
- Docker and Lark deployment: `deploy/docker/`, `deploy/lark/`
- Tests: `tests/`

The CLI is limited to `gateway`, `onboard`, `status`, and `channels status`, plus help/version.

## Change rules

- Keep the critical agent loop small; prefer channel adapters, tools, skills, or MCP servers.
- Preserve WebUI/Mobile bootstrap, pairing, short-lived token, and chat WebSocket compatibility.
- Keep configuration explicit and migration idempotent. Never expose or commit credentials.
- Use `pathlib.Path`, even though Windows is unsupported.
- Use `ruff check`; do not run broad `ruff format` over the repository.
- Add focused regression tests and avoid unrelated mechanical changes.
- Preserve user-owned virtual environments, dependency directories, config, and local deployment secrets.

See `.agent/design.md`, `.agent/security.md`, and `.agent/gotchas.md` for deeper constraints.
