# nanobot 学习助手

一个以 WebUI 为主入口、DeepSeek 为唯一聊天模型 Provider 的学习助手。支持浏览器/PWA、Capacitor Mobile、飞书与 WebSocket Gateway，并集成 Canvas、GitHub、Piazza、Discourse、认证网站和 Playwright 浏览器。

## 产品边界

- 客户端：WebUI、PWA、iOS/Android Mobile。
- Channel：WebSocket、飞书。
- 模型：仅 DeepSeek，默认 `deepseek-chat`；可配置其他 DeepSeek 模型预设。
- Agent：推理流、会话、长期记忆与引用、Dream、文件、Shell、Web、MCP、Cron、Skill、子 Agent 和持续目标。
- 媒体：支持图片/文件上传和视觉输入；不含语音转写与图像生成。
- 不包含：Desktop、Bridge、Benchmark、REST 聊天 API、Python SDK facade、CLI 聊天、其他聊天平台和其他模型 Provider。

## 快速开始（Apple Silicon macOS）

推荐 M5 Mac 使用原生 arm64 的 Python 3.12 + uv、Bun、npm 和 GitHub CLI。只有构建 iOS/Android 原生客户端时才需要 Xcode/Android Studio。

```bash
xcode-select --install
brew install uv bun node gh

uv sync --locked --python 3.12 --extra dev --extra browser
cd webui && bun install --frozen-lockfile
cd ../mobile && npm ci
cd ..

uv run nanobot onboard
uv run nanobot gateway
```

打开 `http://127.0.0.1:8765`。未配置 DeepSeek Key 时 Gateway、WebUI、设置和 Mobile 配对仍可用，聊天会显示配置引导；在 WebUI Settings 保存 Key 后 Provider 会自动重载。

## 仓库结构

```text
gcbot/
├── deploy/        # Linux Docker 与本地飞书/Lark 部署
├── docs/          # 六份产品文档
├── mobile/        # Capacitor Mobile
├── nanobot/       # Python Gateway 与 Agent
├── tests/         # Python 测试
└── webui/         # React/TypeScript WebUI 与 PWA
```

根目录只保留项目元数据、构建入口和维护文件。Docker 路径为 `deploy/docker/`，本地飞书脚本路径为 `deploy/lark/`。

## 文档

- [快速开始](./docs/getting-started.md)
- [架构](./docs/architecture.md)
- [配置](./docs/configuration.md)
- [部署](./docs/deployment.md)
- [客户端与 Channel](./docs/clients-and-channels.md)
- [Agent 能力](./docs/agent-capabilities.md)

## 运维 CLI

```text
nanobot gateway
nanobot onboard
nanobot status
nanobot channels status
nanobot --help
nanobot --version
```

## 验证

```bash
uv lock --check
uv run ruff check nanobot/
uv run pytest -q
cd webui && bun run lint && bun run test && bun run build
cd mobile && npm run build && npx cap sync
NANOBOT_TOKEN_ISSUE_SECRET=ci-only docker compose -f deploy/docker/compose.yaml config
```

Linux Docker 部署见 [deployment.md](./docs/deployment.md)。仓库历史中曾出现过的 DeepSeek、Anthropic、Canvas 等凭证仍需人工轮换；本次整理不会重写 Git 历史。
