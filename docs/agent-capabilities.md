# Agent Capabilities

The core agent remains general-purpose even though its product entry points and provider are narrow.

## Conversation and reasoning

- DeepSeek chat with streamed text and reasoning progress.
- Named DeepSeek presets and quick model switching.
- Tool-call iteration, retry policies, context limits, and output truncation.
- Per-channel or unified sessions, automatic context compaction, and persisted history.
- Long-term memory with source citations and periodic Dream consolidation.
- Sustained goals, background progress, session titles, and reconnect-safe WebUI state.

## Tools

- Workspace-confined read, write, edit, and directory operations.
- Shell commands with timeouts, safety checks, optional workspace restriction, and Linux bubblewrap.
- Web search/fetch with SSRF protection.
- Playwright browser automation for interactive/authenticated browsing.
- MCP clients over stdio, SSE, and streamable HTTP.
- Cron scheduling and heartbeat tasks.
- Skills loaded from built-ins and the configured workspace.
- Sub-agents within configured concurrency limits.
- Notebook/document utilities and self-maintained custom tools where enabled.

## Learning and work integrations

- Canvas LMS: courses, files, assignments, grades, and workspace downloads.
- GitHub: authenticated `gh` workflows and the GitHub skill.
- Piazza: read-only courses, feeds, posts, answers, and follow-ups.
- Discourse: authenticated search and topic reading across configured forums.
- Custom authenticated sites: cookie, bearer, or header-based page access.

Credentials are configured in WebUI Settings and stored in the protected runtime configuration. Piazza, Discourse, and custom-site browser sessions may expire and need reconnecting.

## Commands and boundaries

Slash-command routing remains available inside supported conversations for operations such as help, session or model actions where exposed by the UI/channel. There is no terminal chat command, public REST chat API, audio transcription, image generation, or benchmark runner.

Images and files can still be attached to conversations for supported model input. Agent-generated files are delivered through the channel/media surfaces rather than through an image-generation provider.
