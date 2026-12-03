# Deployment

The maintained targets are Apple Silicon macOS for development and Linux Docker for deployment. Windows deployment is not maintained.

## Local Gateway on macOS

```bash
brew install uv bun node gh
uv sync --locked --python 3.12 --extra dev --extra browser
cd webui && bun install --frozen-lockfile
cd ../mobile && npm ci
cd ..
uv run nanobot gateway
```

The health endpoint is `http://127.0.0.1:18790/health`; WebUI and WebSocket use `http://127.0.0.1:8765`.

## Docker Compose

Docker files live under `deploy/docker/`. Compose starts one Gateway service and exposes only ports `18790` and `8765`.

```bash
export NANOBOT_TOKEN_ISSUE_SECRET='replace-with-a-random-secret'
export NANOBOT_DEVICE_ISOLATION='true'
export NANOBOT_DEVICE_ENROLLMENT_SECRET='replace-with-a-different-random-secret'
docker compose -f deploy/docker/compose.yaml config
docker compose -f deploy/docker/compose.yaml up --build -d
docker compose -f deploy/docker/compose.yaml ps
```

The token-issuance secret is administrator access. Share only the separate device-enrolment secret with ordinary WebUI users. Set `NANOBOT_DEVICE_ISOLATION=false` (the default) when deploying the original single-owner runtime.

The Compose service mounts `${HOME}/.nanobot` into the non-root container user. Put the DeepSeek key and optional Feishu configuration in that mounted config, or save them through WebUI Settings. A missing DeepSeek key does not prevent health, WebUI, or pairing startup.

The Dockerfile builds WebUI with Bun in a dedicated stage and copies only static output into a Python 3.12 runtime. Node and Bun are not installed in the runtime image. The image includes GitHub CLI for the token-based GitHub integration and bubblewrap for the optional Linux shell sandbox.

## Network and TLS

- `18790` is the health/operations port.
- `8765` serves WebUI, bootstrap/media/settings routes, and WebSocket traffic.
- Remote binding must use a token or token-issuance secret.
- For internet access, terminate HTTPS/WSS at a reverse proxy and restrict inbound traffic.
- A domain is not required by the Gateway protocol: an IP address or a provider-assigned tunnel URL works. Plain-IP HTTP is suitable only for testing; use an HTTPS endpoint before users enter device or integration credentials.
- Back up `~/.nanobot` securely; it contains credentials, sessions, memory, pairing state, and uploaded media.

Device isolation separates application state and credentials for cooperative users. Personal shell commands are workspace-restricted and bubblewrap-backed in the maintained Linux image, while personal CLI apps and stdio MCP servers receive private homes and data directories. Installing or importing executable third-party tools still grants that code the privileges available inside its process boundary; only enable trusted packages and MCP commands.

## Feishu/Lark local instance

The isolated Lark setup/bootstrap/Gateway/status workflow lives at `deploy/lark/`:

```bash
cd deploy/lark
cp .env.deepseek.example .env.deepseek
cp .env.lark.example .env.lark
chmod 600 .env.deepseek .env.lark
./setup.sh
./run_status.sh
./run_gateway.sh --verbose
```

See [clients-and-channels.md](./clients-and-channels.md) and [`deploy/lark/README.md`](../deploy/lark/README.md) for Feishu application permissions and pairing behavior.
