# Configuration

Runtime configuration lives at `~/.nanobot/config.json`. Keys accept camelCase and snake_case, while persisted JSON uses camelCase. The current schema is version 2.

The easiest path is WebUI **Settings**. The operational CLI is limited to:

```text
nanobot gateway
nanobot onboard
nanobot status
nanobot channels status
nanobot --help
nanobot --version
```

## Minimal local configuration

```json
{
  "schemaVersion": 2,
  "providers": {
    "deepseek": { "apiKey": "${DEEPSEEK_API_KEY}" }
  },
  "channels": {
    "websocket": {
      "enabled": true,
      "host": "127.0.0.1",
      "port": 8765
    },
    "feishu": { "enabled": false }
  },
  "gateway": { "host": "127.0.0.1", "port": 18790 }
}
```

`${NAME}` resolves an environment variable during load; it is not shell default-value syntax. Missing referenced variables cause a configuration error. Direct secrets are supported but the file must be mode `0600`.

## DeepSeek and models

DeepSeek is the only chat provider. The default preset uses `deepseek-chat`. Named presets may select other DeepSeek model IDs and generation limits, but their provider remains `deepseek`.

```json
{
  "agents": {
    "defaults": {
      "modelPreset": "primary",
      "workspace": "~/.nanobot/workspace",
      "maxToolIterations": 200,
      "timezone": "Asia/Shanghai"
    }
  },
  "modelPresets": {
    "primary": {
      "label": "DeepSeek Chat",
      "provider": "deepseek",
      "model": "deepseek-chat",
      "maxTokens": 8192,
      "contextWindowTokens": 65536,
      "temperature": 0.1
    }
  }
}
```

Without an API key, Gateway, WebUI, settings, bootstrap, and Mobile pairing still start. Chat is disabled with a DeepSeek setup prompt. Saving the key in WebUI reloads the provider without restarting Gateway.

## Remote WebUI and Mobile

Public/LAN binding requires an access token or token-issuance secret:

```json
{
  "channels": {
    "websocket": {
      "enabled": true,
      "host": "0.0.0.0",
      "port": 8765,
      "tokenIssueSecret": "replace-with-a-random-secret"
    }
  }
}
```

Use TLS at a reverse proxy for traffic outside a trusted local network. The QR pairing flow embeds the Gateway URL and issuance secret, then exchanges it for a short-lived WebSocket token.

### Isolated browser devices

For a shared WebUI, enable device isolation and use a separate enrolment secret for ordinary users:

```json
{
  "channels": {
    "websocket": {
      "enabled": true,
      "host": "0.0.0.0",
      "port": 8765,
      "deviceIsolation": true,
      "deviceEnrollmentSecret": "${NANOBOT_DEVICE_ENROLLMENT_SECRET}",
      "tokenIssueSecret": "${NANOBOT_TOKEN_ISSUE_SECRET}",
      "maxActiveDeviceRuntimes": 8,
      "deviceRuntimeIdleMinutes": 30
    }
  }
}
```

`deviceEnrollmentSecret` creates an ordinary browser-device identity. `tokenIssueSecret` and a static `token` remain administrator credentials and must not be shared with ordinary users. Existing pre-isolation sessions and the configured default workspace belong to that administrator.

Each ordinary device receives isolated chat sessions, memory, workspace, uploads, cron jobs, token-usage counters, sidebar state, Playwright profile, MCP configuration/process state, and CLI installation/state. The per-device roots live under `<config-directory>/devices/dev_…`. At most `maxActiveDeviceRuntimes` agent loops stay loaded; an idle loop is released after `deviceRuntimeIdleMinutes` and recreated on demand. Persisted cron schedulers continue running. `NANOBOT_MAX_CONCURRENT_REQUESTS` (default `3`) limits DeepSeek turns across the administrator and all devices.

DeepSeek model configuration and its API key are intentionally server-global. Canvas, GitHub, Piazza, Discourse, custom-site, web-search, and MCP credentials are browser-owned: the WebUI stores them in that browser's local storage and resends a bounded snapshot after each WebSocket connection. The server keeps that snapshot only in memory, although per-device CLI and browser login state may persist below the device root. Signing out removes the device credential and browser-owned settings from that browser.

After a Gateway restart, each browser must reconnect once before its scheduled tasks can use browser-owned credentials again. The credentials are deliberately not restored from server disk.

Plain HTTP remains usable for initial testing, and the WebUI displays a persistent warning. Do not enter real personal API keys or cookies until the public connection uses HTTPS/WSS: HTTP exposes both the long-lived device credential and personal credentials in transit.

## Feishu

```json
{
  "channels": {
    "feishu": {
      "enabled": true,
      "appId": "${FEISHU_APP_ID}",
      "appSecret": "${FEISHU_APP_SECRET}",
      "allowFrom": ["ou_your_open_id"],
      "groupPolicy": "mention",
      "streaming": true,
      "domain": "feishu"
    }
  }
}
```

Use `allowFrom: ["*"]` only for intentionally public bots. Long-connection event delivery does not need a public callback URL.

## Tools and integrations

`tools.restrictToWorkspace` confines file and shell access. `tools.exec.sandbox` may use `bwrap` on Linux. `tools.mcpServers` configures stdio, SSE, or streamable-HTTP MCP services, and `tools.ssrfWhitelist` explicitly permits otherwise-blocked network ranges.

Canvas, GitHub, Piazza, Discourse, and custom authenticated sites are configured under WebUI **Settings → Integrations**. Browser/Playwright and MCP settings live in their corresponding settings sections. Never commit copied browser cookies or tokens.

## Migration

The first schema-v2 load creates one non-overwriting, permission-restricted backup beside the original configuration, removes unsupported providers/channels and retired media/API fields, preserves general agent/tool/workspace/Gateway values, converts the active model preset to DeepSeek when needed, and atomically writes the result. Repeated loads are idempotent.
