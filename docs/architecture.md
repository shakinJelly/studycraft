# Architecture

nanobot is a Gateway-centered learning assistant. The browser WebUI/PWA, Capacitor Mobile client, and Feishu adapter share one asynchronous agent backend.

```text
WebUI / PWA ─┐
Mobile ──────┼─> WebSocket Channel ─┐
Feishu ──────┴─> Feishu Channel ────┼─> MessageBus -> AgentLoop -> AgentRunner
                                    │                         ├-> DeepSeek
                                    └<──── outbound events <──┴-> Tools / Skills / MCP
```

## Runtime flow

1. `nanobot gateway` loads and migrates `~/.nanobot/config.json`.
2. `ChannelManager` starts only WebSocket and enabled Feishu channels.
3. A channel publishes an `InboundMessage` to the async `MessageBus`.
4. `AgentLoop` resolves the session, memory, context, hooks, and runtime state.
5. `AgentRunner` sends the conversation to DeepSeek, executes tool calls, and streams progress.
6. Outbound events return to the originating channel. WebUI/Mobile additionally receive turn, reasoning, memory-reference, model, goal, and title events.

## Components

- `nanobot/agent/`: loop, runner, context, memory, and built-in tools.
- `nanobot/channels/`: WebSocket and Feishu adapters plus their manager.
- `nanobot/providers/`: the DeepSeek OpenAI-compatible chat implementation and provider contract.
- `nanobot/session/`: history, compaction, sustained goals, and WebUI turn coordination.
- `nanobot/config/`: Pydantic schema, schema-v2 migration, backup, and atomic persistence.
- `nanobot/pairing/`: sender and mobile pairing state.
- `nanobot/cron/`, `nanobot/skills/`: scheduled work and reusable agent instructions.
- `nanobot/webui/`, `nanobot/web/`: Gateway HTTP/bootstrap surfaces and bundled SPA assets.
- `webui/`: React, TypeScript, Vite, PWA, and WebSocket client source.
- `mobile/`: Capacitor wrapper around the built WebUI.

There is no desktop/native-host branch, WhatsApp Bridge, public OpenAI-compatible REST API, Python SDK facade, CLI chat loop, benchmark product, transcription pipeline, or image-generation service.

## Extension boundaries

Keep `AgentLoop` and `AgentRunner` small. Add execution capabilities as tools, skills, cron tasks, or MCP servers. Wire-format behavior belongs in the WebSocket/Feishu adapters or WebUI turn coordinator. The product does not discover external channel plugins, and chat-provider resolution always stays on DeepSeek.

Security boundaries are documented in [SECURITY.md](../SECURITY.md) and [`.agent/security.md`](../.agent/security.md).
