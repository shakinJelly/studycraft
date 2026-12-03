# Security Policy

## Reporting a vulnerability

Do not open a public issue for a suspected vulnerability. Use GitHub's private security advisory flow and include reproduction steps, impact, affected versions, and a suggested fix when available.

## Credentials

- Keep DeepSeek, Feishu, Canvas, GitHub, and custom-site credentials out of Git.
- Protect `~/.nanobot/config.json` and local `.env` files with mode `0600`.
- Use separate credentials and spending limits for development and production.
- Rotate credentials immediately if they appear in logs, commits, screenshots, or shared archives.
- Credentials formerly present in repository history must be rotated manually; this repository does not rewrite history automatically.

## Access and pairing

- Configure Feishu `allowFrom` and group/DM policies explicitly. An empty allow list denies access; use `['*']` only when public access is intentional.
- Protect the WebSocket token-issuance secret and rotate it when a paired device is lost.
- Bind deployments only to intended interfaces and place public deployments behind TLS termination.

## Agent tools

The agent can access files, execute shell commands, and make network requests. Use a dedicated operating-system user and a dedicated workspace. Enable `restrictToWorkspace`; on Linux, prefer the `bwrap` sandbox included in the Docker image. Bubblewrap is not available on macOS, so local macOS runs rely on workspace restriction and normal account permissions.

Do not bypass:

- filesystem path containment in the file tools;
- SSRF checks for outbound HTTP and MCP traffic;
- shell command validation, timeouts, and output limits;
- pairing and channel authorization.

## Data and dependencies

Conversation history, uploaded files, logs, and long-term memory may contain private data. Protect `~/.nanobot`, restrict backup access, and review DeepSeek and integration-provider privacy policies before using sensitive material.

Use the tracked lockfiles and review dependency changes:

```bash
uv lock --check
cd webui && bun install --frozen-lockfile
cd ../mobile && npm ci
```

For production, run the non-root Docker image from `deploy/docker/`, monitor logs and model usage, and keep Docker, Python, Bun build dependencies, and npm dependencies patched.
