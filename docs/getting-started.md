# Getting Started

## Choose an environment

For a MacBook M5, use native arm64 Python 3.12 through uv, Bun for WebUI, npm for the Capacitor wrapper, and GitHub CLI for the token-based GitHub integration. This is the fastest development setup. Use Docker Desktop only when you need to match the Linux deployment image. Xcode is required only for iOS; Android Studio is required only for Android.

```bash
xcode-select --install
brew install uv bun node gh
```

## Install

```bash
git clone https://github.com/shakinJelly/gcbot.git
cd gcbot
uv sync --locked --python 3.12 --extra dev --extra browser
cd webui && bun install --frozen-lockfile
cd ../mobile && npm ci
cd ..
```

## Start

```bash
uv run nanobot onboard
uv run nanobot gateway
```

Open `http://127.0.0.1:8765`. If DeepSeek is not configured, WebUI still opens and Mobile can pair; chat remains disabled until a key is saved in **Settings → Models**.

For frontend HMR, keep Gateway running and start a second terminal:

```bash
cd webui
bun run dev
```

Open `http://127.0.0.1:5173`. The dev server proxies Gateway routes and WebSocket traffic to port `8765` by default; set `NANOBOT_API_URL` to use another Gateway.

## Connect optional surfaces

- Feishu: create a bot application, configure credentials and access policy in Settings, then restart/enable the channel as prompted.
- Mobile: build with `cd mobile && npm run build`, create a native platform once, and scan the pairing QR shown in WebUI Settings.
- Learning integrations: connect Canvas, GitHub, Piazza, Discourse, or an authenticated custom site in Settings → Integrations.

Next: [configuration](./configuration.md), [clients and channels](./clients-and-channels.md), [deployment](./deployment.md), and [agent capabilities](./agent-capabilities.md).
