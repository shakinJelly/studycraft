"""Tests for the local browser automation tools (nanobot/agent/tools/browser.py).

All tests run without Playwright installed: the browser session is replaced by
fakes. The real launch path is exercised only in a user's environment with the
``browser`` extra installed.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import nanobot.agent.tools.browser as browser_mod
from nanobot.agent.tools.browser import (
    _SESSIONS,
    BrowserActTool,
    BrowserGotoTool,
    BrowserReadTool,
    BrowserToolConfig,
    _BrowserSession,
    _get_session,
)

# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class FakePage:
    def __init__(self, html: str = "<html><body><p>Hello Piazza</p></body></html>",
                 title: str = "Example") -> None:
        self._html = html
        self._title = title
        self.url = "https://example.com/start"
        self.actions: list[tuple] = []
        self.keyboard = SimpleNamespace(press=self._press)
        self.mouse = SimpleNamespace(wheel=self._wheel)

    def is_closed(self) -> bool:
        return False

    async def content(self) -> str:
        return self._html

    async def title(self) -> str:
        return self._title

    async def goto(self, url: str, **kwargs) -> None:
        self.url = url
        self.actions.append(("goto", url))

    async def wait_for_load_state(self, *args, **kwargs) -> None:
        pass

    async def click(self, selector: str) -> None:
        self.actions.append(("click", selector))

    async def fill(self, selector: str, text: str) -> None:
        self.actions.append(("fill", selector, text))

    async def go_back(self, **kwargs) -> None:
        self.actions.append(("back",))

    async def _press(self, key: str) -> None:
        self.actions.append(("press", key))

    async def _wheel(self, dx: int, dy: int) -> None:
        self.actions.append(("scroll", dy))


class FakeSession:
    def __init__(self, page: FakePage | None = None, error: Exception | None = None) -> None:
        self._page = page or FakePage()
        self._error = error

    async def page(self) -> FakePage:
        if self._error is not None:
            raise self._error
        return self._page


def _make_tool(tool_cls, session: FakeSession, monkeypatch):
    monkeypatch.setattr(browser_mod, "_get_session", lambda cfg: session)
    return tool_cls(BrowserToolConfig(enable=True))


def _ctx(cfg: BrowserToolConfig | None) -> SimpleNamespace:
    return SimpleNamespace(config=SimpleNamespace(browser=cfg))


# ---------------------------------------------------------------------------
# Config / gating
# ---------------------------------------------------------------------------


def test_disabled_by_default():
    assert BrowserToolConfig().enable is False
    assert BrowserGotoTool.enabled(_ctx(BrowserToolConfig())) is False
    assert BrowserGotoTool.enabled(_ctx(None)) is False
    assert BrowserGotoTool.enabled(_ctx(BrowserToolConfig(enable=True))) is True


def test_config_accepts_camel_case_aliases():
    cfg = BrowserToolConfig.model_validate(
        {"enable": True, "userDataDir": "/tmp/prof", "navTimeoutS": 60, "headless": True}
    )
    assert cfg.user_data_dir == "/tmp/prof"
    assert cfg.nav_timeout_s == 60
    assert cfg.headless is True


def test_session_shared_per_profile_dir():
    _SESSIONS.clear()
    a = BrowserToolConfig(enable=True, user_data_dir="/tmp/prof-x")
    b = BrowserToolConfig(enable=True, user_data_dir="/tmp/prof-x", headless=True)
    sa = _get_session(a)
    sb = _get_session(b)
    assert sa is sb
    # Newest config object wins for the next (re)launch.
    assert sa.config is b
    _SESSIONS.clear()


# ---------------------------------------------------------------------------
# browser_goto
# ---------------------------------------------------------------------------


async def test_goto_rejects_non_http(monkeypatch):
    tool = _make_tool(BrowserGotoTool, FakeSession(), monkeypatch)
    result = json.loads(await tool.execute(url="file:///etc/passwd"))
    assert "error" in result


async def test_goto_rejects_ssrf_blocked(monkeypatch):
    session = FakeSession()
    tool = _make_tool(BrowserGotoTool, session, monkeypatch)
    monkeypatch.setattr(browser_mod, "_validate_url_safe", lambda url: (False, "blocked"))
    result = json.loads(await tool.execute(url="https://internal.example/"))
    assert "URL validation failed" in result["error"]
    assert session._page.actions == []  # never navigated


async def test_goto_navigates_and_extracts(monkeypatch):
    page = FakePage(html="<html><body><h1>Course</h1><p>Welcome</p></body></html>")
    tool = _make_tool(BrowserGotoTool, FakeSession(page), monkeypatch)
    monkeypatch.setattr(browser_mod, "_validate_url_safe", lambda url: (True, ""))
    result = json.loads(await tool.execute(url="https://piazza.com/class/abc"))
    assert result["url"] == "https://piazza.com/class/abc"
    assert result["untrusted"] is True
    assert "Welcome" in result["text"]
    assert ("goto", "https://piazza.com/class/abc") in page.actions


async def test_goto_reports_missing_playwright(monkeypatch):
    session = FakeSession(error=RuntimeError(browser_mod._INSTALL_HINT))
    tool = _make_tool(BrowserGotoTool, session, monkeypatch)
    monkeypatch.setattr(browser_mod, "_validate_url_safe", lambda url: (True, ""))
    result = json.loads(await tool.execute(url="https://example.com/"))
    assert "Playwright is not installed" in result["error"]


# ---------------------------------------------------------------------------
# browser_read / browser_act
# ---------------------------------------------------------------------------


async def test_read_returns_current_page(monkeypatch):
    page = FakePage(html="<html><body>after login</body></html>", title="Dashboard")
    tool = _make_tool(BrowserReadTool, FakeSession(page), monkeypatch)
    result = json.loads(await tool.execute())
    assert result["title"] == "Dashboard"
    assert "after login" in result["text"]


async def test_act_click_requires_selector(monkeypatch):
    session = FakeSession()
    tool = _make_tool(BrowserActTool, session, monkeypatch)
    result = json.loads(await tool.execute(action="click"))
    assert "requires a selector" in result["error"]
    assert session._page.actions == []


async def test_act_dispatch(monkeypatch):
    page = FakePage()
    tool = _make_tool(BrowserActTool, FakeSession(page), monkeypatch)
    await tool.execute(action="click", selector="text=Next")
    await tool.execute(action="fill", selector="#q", text="hw3")
    await tool.execute(action="press", text="Enter")
    await tool.execute(action="scroll")
    await tool.execute(action="back")
    kinds = [a[0] for a in page.actions]
    assert kinds == ["click", "fill", "press", "scroll", "back"]


# ---------------------------------------------------------------------------
# Session lifecycle
# ---------------------------------------------------------------------------


class _FakeContext:
    def __init__(self, connected: bool = True) -> None:
        self.browser = SimpleNamespace(is_connected=lambda: connected)
        self.pages: list[FakePage] = []

    async def new_page(self) -> FakePage:
        page = FakePage()
        self.pages.append(page)
        return page


async def test_session_relaunches_after_window_closed(monkeypatch):
    session = _BrowserSession(BrowserToolConfig(enable=True))
    launches: list[_FakeContext] = []

    async def fake_launch():
        ctx = _FakeContext(connected=len(launches) > 0)  # first context reads as dead
        launches.append(ctx)
        return ctx

    monkeypatch.setattr(session, "_launch", fake_launch)
    await session.page()   # launch #1 — immediately looks disconnected
    await session.page()   # detected dead -> relaunch
    assert len(launches) == 2


async def test_session_reuses_live_context(monkeypatch):
    session = _BrowserSession(BrowserToolConfig(enable=True))
    launches: list[_FakeContext] = []

    async def fake_launch():
        ctx = _FakeContext(connected=True)
        launches.append(ctx)
        return ctx

    monkeypatch.setattr(session, "_launch", fake_launch)
    first = await session.page()
    second = await session.page()
    assert len(launches) == 1
    assert first is second
