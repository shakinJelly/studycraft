# nanobot WebUI

The React/TypeScript WebUI is the primary client, served by `nanobot gateway` at `http://127.0.0.1:8765`. Production builds are written to `../nanobot/web/dist` and bundled into the Python package and Docker image.

## Develop

From the repository root, install the Python environment first:

```bash
uv sync --locked --python 3.12 --extra dev --extra browser
uv run nanobot gateway
```

In a second terminal:

```bash
cd webui
bun install --frozen-lockfile
bun run dev
```

Open `http://127.0.0.1:5173`. Vite proxies Gateway HTTP and WebSocket traffic to `http://127.0.0.1:8765`; override it with `NANOBOT_API_URL=http://host:port`.

## Verify and build

```bash
bun run lint
bun run test
bun run build
```

This directory intentionally tracks only `bun.lock`; npm installation is not supported here. For remote access, pairing, Mobile, and protocol details, see [`docs/clients-and-channels.md`](../docs/clients-and-channels.md).
