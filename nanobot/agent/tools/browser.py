"""Local browser automation with a persistent, user-owned login session.

Drives a real Chromium window (Playwright) so the agent can read and interact
with pages that require login — e.g. a Piazza course forum — WITHOUT ever
handling the user's credentials. The flow:

1. The agent calls ``browser_goto`` with the target URL. The browser window is
   **visible** on the gateway machine (``tools.browser.headless`` defaults to
   false) and uses a persistent profile directory, so cookies survive restarts.
2. If the page shows a login wall, the agent tells the user to log in manually
   in that window. Passwords / cookies / session tokens are typed by the user
   directly into the site and never pass through the agent or the chat.
3. After the user confirms, the agent continues in the same browser context
   (``browser_read`` / ``browser_goto`` / ``browser_act`` / screenshots), now
   authenticated by the session stored in the profile.

Playwright is an optional dependency::

    pip install 'nanobot-ai[browser]'
    python -m playwright install chromium

Security notes:

- Top-level navigations are validated against the SSRF policy in
  ``nanobot.security.network`` (same as web_fetch). Subresource requests made
  by the page itself are not interceptable this way — the browser behaves like
  the user's own browser, which is the point of the feature.
- The persistent profile lives in ``tools.browser.userDataDir`` (default
  ``~/.nanobot/browser-profile``) and holds real session cookies. It is as
  sensitive as a browser profile — never a workspace file.
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from loguru import logger
from pydantic import Field

from nanobot.agent.tools.base import Tool, tool_parameters
from nanobot.agent.tools.schema import (
    BooleanSchema,
    StringSchema,
    tool_parameters_schema,
)
from nanobot.agent.tools.web import (
    _UNTRUSTED_BANNER,
    _normalize,
    _strip_tags,
    _validate_url_safe,
)
from nanobot.config.paths import get_media_dir
from nanobot.config.schema import Base

_MAX_CHARS = 50_000
_INSTALL_HINT = (
    "Playwright is not installed. Install with: pip install 'nanobot-ai[browser]' "
    "then: python -m playwright install chromium"
)
_LOGIN_HINT = (
    "If this page requires login, ask the user to log in manually in the browser "
    "window that is open on their machine, wait for them to confirm in chat, then "
    "call browser_read to continue in the same session. Never ask the user for "
    "passwords, cookies, or session tokens."
)


class BrowserToolConfig(Base):
    """Browser automation tool configuration (``tools.browser``)."""

    enable: bool = False
    # Persistent profile dir; holds login cookies across gateway restarts.
    user_data_dir: str = "~/.nanobot/browser-profile"
    # Visible window by default: manual login is the core flow.
    headless: bool = False
    # Playwright browser channel, e.g. "chrome" or "msedge" to reuse an
    # installed browser instead of the bundled Chromium. Empty = Chromium.
    channel: str = ""
    nav_timeout_s: int = Field(default=30, ge=5, le=300)
    # Optional runtime-owned output directory. Blank preserves the shared
    # media directory used by the administrator runtime.
    screenshot_dir: str = ""


class _BrowserSession:
    """One persistent browser context shared by all browser tools in a process.

    Lazily started on first use; relaunched transparently when the user closes
    the window. The persistent ``user_data_dir`` keeps login sessions across
    both window closes and gateway restarts.
    """

    def __init__(self, config: BrowserToolConfig) -> None:
        self.config = config
        self._pw: Any = None
        self._context: Any = None
        self._lock = asyncio.Lock()

    async def _launch(self) -> Any:
        try:
            from playwright.async_api import async_playwright
        except ImportError as e:
            raise RuntimeError(_INSTALL_HINT) from e

        if self._pw is None:
            self._pw = await async_playwright().start()
        profile = Path(self.config.user_data_dir).expanduser()
        profile.mkdir(parents=True, exist_ok=True)
        kwargs: dict[str, Any] = {
            "headless": self.config.headless,
            "viewport": {"width": 1280, "height": 900},
        }
        if self.config.channel:
            kwargs["channel"] = self.config.channel
        context = await self._pw.chromium.launch_persistent_context(str(profile), **kwargs)
        context.set_default_navigation_timeout(self.config.nav_timeout_s * 1000)
        context.set_default_timeout(self.config.nav_timeout_s * 1000)
        return context

    @staticmethod
    def _is_live(context: Any) -> bool:
        try:
            # Closed persistent contexts drop their browser connection.
            browser = context.browser
            return browser is None or browser.is_connected()
        except Exception:
            return False

    async def page(self) -> Any:
        """Return the current page, (re)launching the context if needed."""
        async with self._lock:
            if self._context is None or not self._is_live(self._context):
                self._context = await self._launch()
            pages = self._context.pages
            open_pages = [p for p in pages if not p.is_closed()]
            if open_pages:
                return open_pages[-1]
            return await self._context.new_page()

    async def close(self) -> None:
        async with self._lock:
            if self._context is not None:
                try:
                    await self._context.close()
                except Exception:
                    pass
                self._context = None
            if self._pw is not None:
                try:
                    await self._pw.stop()
                except Exception:
                    pass
                self._pw = None


_SESSIONS: dict[str, _BrowserSession] = {}


def _get_session(config: BrowserToolConfig) -> _BrowserSession:
    """Process-wide session keyed by profile dir.

    Keying by profile (not config object) means a settings reload that rebuilds
    the Config reuses the live context instead of racing it for the profile
    lock; the fresh config object still applies on the next (re)launch.
    """
    key = str(Path(config.user_data_dir).expanduser())
    session = _SESSIONS.get(key)
    if session is None:
        session = _BrowserSession(config)
        _SESSIONS[key] = session
    else:
        session.config = config
    return session


def _config_from_ctx(ctx: Any) -> BrowserToolConfig | None:
    cfg = getattr(ctx.config, "browser", None)
    return cfg if isinstance(cfg, BrowserToolConfig) else None


def _extract_html(html_text: str) -> tuple[str, str]:
    """Extract readable text from HTML, preferring readability-lxml."""
    try:
        from readability import Document

        doc = Document(html_text)
        content = _normalize(_strip_tags(doc.summary()))
        title = doc.title()
        if title:
            content = f"# {title}\n\n{content}"
        return content, "readability"
    except Exception:
        return _normalize(_strip_tags(html_text)), "html"


async def _page_payload(page: Any, *, extra: dict[str, Any] | None = None) -> str:
    """Shared result shape: current URL, title, extracted readable text."""
    text, extractor = _extract_html(await page.content())
    truncated = len(text) > _MAX_CHARS
    if truncated:
        text = text[:_MAX_CHARS]
    payload: dict[str, Any] = {
        "url": page.url,
        "title": await page.title(),
        "extractor": extractor,
        "truncated": truncated,
        "untrusted": True,
        "text": f"{_UNTRUSTED_BANNER}\n\n{text}",
    }
    if extra:
        payload.update(extra)
    return json.dumps(payload, ensure_ascii=False)


async def close_browser_session(user_data_dir: str | Path) -> None:
    """Close and forget the live browser associated with one profile directory."""

    key = str(Path(user_data_dir).expanduser())
    session = _SESSIONS.pop(key, None)
    if session is not None:
        await session.close()


def _error(message: str, **fields: Any) -> str:
    return json.dumps({"error": message, **fields}, ensure_ascii=False)


class _BrowserToolBase(Tool):
    """Shared plumbing: config gating and access to the singleton session."""

    config_key = "browser"
    # One shared window; keep it out of subagent scopes so parallel agents
    # don't fight over a single page.
    _scopes = {"core"}

    def __init__(self, config: BrowserToolConfig) -> None:
        self._config = config

    @classmethod
    def config_cls(cls) -> type[Base]:
        return BrowserToolConfig

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        cfg = _config_from_ctx(ctx)
        return bool(cfg and cfg.enable)

    @classmethod
    def create(cls, ctx: Any) -> Tool:
        return cls(_config_from_ctx(ctx) or BrowserToolConfig())

    @property
    def _session(self) -> _BrowserSession:
        return _get_session(self._config)


@tool_parameters(
    tool_parameters_schema(
        url=StringSchema("Absolute http(s) URL to open, e.g. https://piazza.com/class/xxxx"),
        required=["url"],
    )
)
class BrowserGotoTool(_BrowserToolBase):
    """Navigate the shared browser window and return the page text."""

    @property
    def name(self) -> str:
        return "browser_goto"

    @property
    def description(self) -> str:
        return (
            "Navigate the local browser window (persistent login session) to a URL and "
            "return the page's readable text. The window is visible on the user's "
            f"machine. {_LOGIN_HINT}"
        )

    async def execute(self, url: str, **kwargs: Any) -> Any:
        url = (url or "").strip(" \t\r\n`\"'")
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return _error("Only http(s) URLs are supported", url=url)
        is_valid, error_msg = _validate_url_safe(url)
        if not is_valid:
            return _error(f"URL validation failed: {error_msg}", url=url)
        try:
            page = await self._session.page()
            await page.goto(url, wait_until="domcontentloaded")
            # Give SPAs a beat to render before extraction.
            try:
                await page.wait_for_load_state("networkidle", timeout=5_000)
            except Exception:
                pass
        except RuntimeError as e:
            return _error(str(e))
        except Exception as e:
            logger.exception("browser_goto failed for {}", url)
            return _error(str(e), url=url)
        return await _page_payload(page, extra={"hint": _LOGIN_HINT})


@tool_parameters(tool_parameters_schema())
class BrowserReadTool(_BrowserToolBase):
    """Re-read the current page (e.g. after the user logged in manually)."""

    @property
    def name(self) -> str:
        return "browser_read"

    @property
    def description(self) -> str:
        return (
            "Return the readable text of the page currently shown in the local browser "
            "window. Use after the user logged in manually, after browser_act, or when "
            "the page updated itself."
        )

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, **kwargs: Any) -> Any:
        try:
            page = await self._session.page()
        except RuntimeError as e:
            return _error(str(e))
        except Exception as e:
            logger.exception("browser_read failed")
            return _error(str(e))
        return await _page_payload(page)


@tool_parameters(
    tool_parameters_schema(
        action=StringSchema(
            "Interaction to perform on the current page.",
            enum=("click", "fill", "press", "scroll", "back"),
        ),
        selector=StringSchema(
            "CSS selector or Playwright text selector (e.g. 'text=Next'). Required for "
            "click and fill.",
            nullable=True,
        ),
        text=StringSchema(
            "Text to type for fill, or key name for press (e.g. 'Enter'). NEVER use "
            "this for the user's passwords or other credentials — the user types those "
            "into the browser window themselves.",
            nullable=True,
        ),
        required=["action"],
    )
)
class BrowserActTool(_BrowserToolBase):
    """Interact with the current page: click, fill, press keys, scroll, go back."""

    @property
    def name(self) -> str:
        return "browser_act"

    @property
    def description(self) -> str:
        return (
            "Interact with the page in the local browser window: click a selector, fill "
            "an input, press a key, scroll down one screen, or navigate back. Returns "
            "the page text after the action. Never enter user credentials with this "
            "tool — for logins, the user types directly into the visible window."
        )

    async def execute(
        self,
        action: str,
        selector: str | None = None,
        text: str | None = None,
        **kwargs: Any,
    ) -> Any:
        if action in ("click", "fill") and not selector:
            return _error(f"{action} requires a selector")
        try:
            page = await self._session.page()
            if action == "click":
                await page.click(selector)
            elif action == "fill":
                await page.fill(selector, text or "")
            elif action == "press":
                await page.keyboard.press(text or "Enter")
            elif action == "scroll":
                await page.mouse.wheel(0, 900)
            elif action == "back":
                await page.go_back(wait_until="domcontentloaded")
            else:  # pragma: no cover - schema enum blocks this
                return _error(f"Unknown action: {action}")
            try:
                await page.wait_for_load_state("networkidle", timeout=5_000)
            except Exception:
                pass
        except RuntimeError as e:
            return _error(str(e))
        except Exception as e:
            logger.exception("browser_act {} failed", action)
            return _error(str(e), action=action)
        return await _page_payload(page, extra={"action": action})


@tool_parameters(
    tool_parameters_schema(
        full_page=BooleanSchema(
            description="Capture the full scrollable page instead of the viewport.",
            default=False,
        ),
    )
)
class BrowserScreenshotTool(_BrowserToolBase):
    """Screenshot the current page to the media dir and return the file path."""

    @property
    def name(self) -> str:
        return "browser_screenshot"

    @property
    def description(self) -> str:
        return (
            "Take a PNG screenshot of the page currently shown in the local browser "
            "window and return its file path (useful to send to the user or to inspect "
            "layouts that don't extract well as text)."
        )

    async def execute(self, full_page: bool = False, **kwargs: Any) -> Any:
        try:
            page = await self._session.page()
            output_dir = (
                Path(self._config.screenshot_dir).expanduser()
                if self._config.screenshot_dir
                else get_media_dir("browser")
            )
            output_dir.mkdir(parents=True, exist_ok=True)
            path = output_dir / f"screenshot-{int(time.time() * 1000)}.png"
            await page.screenshot(path=str(path), full_page=bool(full_page))
        except RuntimeError as e:
            return _error(str(e))
        except Exception as e:
            logger.exception("browser_screenshot failed")
            return _error(str(e))
        return json.dumps(
            {"path": str(path), "url": page.url, "title": await page.title()},
            ensure_ascii=False,
        )
