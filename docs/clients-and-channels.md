# Clients and Channels

The supported client surfaces are browser WebUI/PWA, Capacitor Mobile, and Feishu. WebSocket and Feishu are the only built-in channels and no external channel plugins are loaded.

## Browser WebUI and PWA

Gateway serves the production SPA and multiplexed WebSocket on port `8765`. WebUI provides chat, reasoning progress, tool status, memory citations, model preset switching, settings, sessions, goals, uploads, PWA installation, responsive layouts, and a mobile-pairing QR code.

Images and files may be uploaded as model input. Voice recording/transcription and image generation are not supported.

## Mobile

`mobile/` is a Capacitor shell around the same built WebUI; Python does not run on the phone. The client stores a Gateway URL and pairing secret locally, calls `/webui/bootstrap` through native HTTP, receives a short-lived token and WebSocket URL, then connects to the existing chat protocol.

```bash
cd mobile
npm ci
npm run build
npm run add:ios       # once, requires Xcode/CocoaPods
# or npm run add:android  # once, requires Android Studio
```

The QR scanner needs native camera permissions described in [`mobile/README.md`](../mobile/README.md). Signing out clears the saved Gateway connection.

## WebSocket authentication and compatibility

Local-only access may use the default `127.0.0.1` binding. Remote/LAN access requires a static token or `tokenIssueSecret`; the Gateway refuses an unauthenticated `0.0.0.0` WebSocket binding. `/webui/bootstrap` exchanges the issuance secret for a short-lived token without exposing permanent credentials to normal chat frames.

With `deviceIsolation` enabled, bootstrap instead binds every short-lived API/WebSocket token to either the legacy administrator or one enrolled browser device. A new browser presents `deviceEnrollmentSecret` once, stores the returned device credential locally, and uses it for later token refreshes. Chat IDs carry their owner namespace, and HTTP session/workspace/settings routes enforce the same principal. An ordinary device cannot attach to another device's chat or use cross-channel message delivery.

Personal integration settings are synchronized before the first chat turn and after reconnect. Different browsers can therefore use different source API keys concurrently without last-writer-wins changes to `config.json`. Copying a browser profile or its device credential intentionally copies that identity; use separate browser profiles for separate users.

The retained protocol includes chat/session history, streamed deltas, reasoning, tool progress, final replies, model presets, memory references, uploads, settings, goals, titles, QR pairing, and reconnect state. Retired transcription and image-generation message types are rejected.

## Feishu

Feishu uses the platform long-connection SDK, so inbound events do not require a public webhook. Supported behavior includes text, image and file input; group/DM policies; sender pairing; reply threading; progress/reasoning state; streamed cards when enabled; and final replies.

Minimum setup:

1. Create a Feishu/Lark application and enable Bot capability.
2. Grant message receive/send permissions and subscribe to `im.message.receive_v1` with long connection.
3. Add intended users to the application's availability scope and publish a version.
4. Configure App ID, App Secret, `allowFrom`, group policy, and streaming in WebUI Settings.
5. Start `nanobot gateway` and verify with `nanobot channels status`.

Use `groupPolicy: "mention"` to reply only when mentioned. Unauthorized direct-message senders receive a pairing code when pairing is enabled. Voice messages do not enter the agent and receive: “暂不支持语音消息，请发送文字或文件”.

The isolated Lark CLI-app setup, environment loading, Gateway, and status scripts are under [`deploy/lark/`](../deploy/lark/). They complement the native Feishu channel; they are not a separate chat entry point.
