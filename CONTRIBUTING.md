# Contributing

Contributions are welcome when they fit the supported WebUI + Feishu + Mobile product boundary described in [README.md](./README.md). For large changes, open an issue or draft pull request first.

## Development setup

The maintained local environment is Apple Silicon macOS with Python 3.12, uv, Bun, and npm. Linux is supported through Docker; Windows is not maintained.

```bash
git clone https://github.com/shakinJelly/gcbot.git
cd gcbot
uv sync --locked --python 3.12 --extra dev --extra browser
cd webui && bun install --frozen-lockfile
cd ../mobile && npm ci
```

Keep feature branches focused and do not include local credentials, generated caches, virtual environments, `node_modules`, or unrelated formatting churn.

## Required checks

```bash
uv lock --check
uv run ruff check nanobot/
uv run pytest -q
cd webui && bun run lint && bun run test && bun run build
cd mobile && npm run build && npx cap sync
NANOBOT_TOKEN_ISSUE_SECRET=ci-only docker compose -f deploy/docker/compose.yaml config
```

Use Python 3.12, asyncio patterns, and the existing 100-character lint target. Prefer small, readable changes. Do not run broad `ruff format` operations over existing files.

By submitting a contribution, you confirm that you have the right to submit it and agree that it is licensed under the MIT License.
