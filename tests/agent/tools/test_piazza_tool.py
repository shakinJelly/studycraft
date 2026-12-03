"""Tests for the Piazza tools (nanobot/agent/tools/piazza.py).

All network is mocked via the module-level `_call`, so these run without any
credentials, cookie, or live Piazza access.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import nanobot.agent.tools.piazza as pz
from nanobot.agent.tools.piazza import PiazzaGetFeedTool, PiazzaGetPostTool

# ---------------------------------------------------------------------------
# Fixtures / fakes
# ---------------------------------------------------------------------------

STATUS = {
    "networks": [
        {"id": "l1hzqox6gb3293", "name": "Advising Center", "term": "Other",
         "course_number": "", "school": "SJTU"},
        {"id": "mffstjdd39v13k", "name": "ECE3700J", "term": "Fall 2025",
         "course_number": "ECE 3700J", "school": "SJTU"},
    ]
}

FEED = {"feed": [
    {"id": "cid_a", "nr": 6, "type": "note", "subject": "Adviser intro",
     "content_snipet": "office hours &amp; contacts", "folders": ["ac"], "tags": ["pin"],
     "num_favorites": 1, "no_answer_followup": 0, "modified": "2025-09-01"},
    {"id": "cid_b", "nr": 17, "type": "question", "subject": "humanities credits",
     "content_snipet": "how many HU credits?", "folders": ["dd"], "tags": [],
     "num_favorites": 0, "no_answer_followup": 1, "modified": "2025-09-02"},
]}

POST = {
    "nr": 17, "type": "question", "status": "active", "folders": ["dd"],
    "history": [{"subject": "humanities credits", "content": "<p>How many <b>HU</b> credits?</p>"}],
    "children": [
        {"type": "i_answer", "history": [{"content": "<p>16 credits total.</p>"}]},
        {"type": "s_answer", "history": [{"content": "<p>I think it is 16.</p>"}]},
        {"type": "followup", "subject": "<p>can DD transfer?</p>",
         "children": [{"subject": "yes"}, {"subject": "depends"}]},
    ],
}


def _router(mapping):
    """Return a fake _call that dispatches by method name."""
    def fake(method, params):
        return mapping.get(method, {"error": f"unexpected method {method}"})
    return fake


def _ctx(cookie=""):
    piazza = SimpleNamespace(session_cookie=cookie, base_url="", use_proxy=False)
    return SimpleNamespace(config=SimpleNamespace(integrations=SimpleNamespace(piazza=piazza)))


# ---------------------------------------------------------------------------
# Gating / config
# ---------------------------------------------------------------------------


def test_disabled_without_cookie(monkeypatch):
    monkeypatch.delenv("PIAZZA_SESSION_COOKIE", raising=False)
    pz._PIAZZA_CFG.update({"cookie": "", "base_url": "", "use_proxy": False})
    assert PiazzaGetFeedTool.enabled(_ctx(cookie="")) is False


def test_enabled_with_cookie(monkeypatch):
    monkeypatch.delenv("PIAZZA_SESSION_COOKIE", raising=False)
    assert PiazzaGetFeedTool.enabled(_ctx(cookie="session_id=abc; piazza_session=x")) is True


def test_enabled_via_env_fallback(monkeypatch):
    monkeypatch.setenv("PIAZZA_SESSION_COOKIE", "session_id=abc; x=1")
    pz._PIAZZA_CFG.update({"cookie": "", "base_url": "", "use_proxy": False})
    # config present but blank -> falls back to env
    assert PiazzaGetFeedTool.enabled(_ctx(cookie="")) is True


def test_csrf_token_extracted_from_session_id():
    assert pz._csrf_token("foo=1; session_id=TOKEN123; bar=2") == "TOKEN123"
    assert pz._csrf_token("no-session-here=1") == ""


def test_strip_html_to_text():
    assert pz._strip_html("<p>a<br>b</p><b>c</b>") == "a\nb\nc"
    assert pz._strip_html("x &amp; y") == "x & y"


# ---------------------------------------------------------------------------
# piazza_list_courses
# ---------------------------------------------------------------------------


async def test_list_courses(monkeypatch):
    monkeypatch.setattr(pz, "_call", _router({"user.status": STATUS}))
    out = json.loads(await pz.PiazzaListCoursesTool().execute())
    assert out["count"] == 2
    assert out["courses"][0]["nid"] == "l1hzqox6gb3293"
    assert out["courses"][1]["course_number"] == "ECE 3700J"


async def test_list_courses_surfaces_error(monkeypatch):
    monkeypatch.setattr(pz, "_call", _router({"user.status": {"error": "expired"}}))
    out = json.loads(await pz.PiazzaListCoursesTool().execute())
    assert "error" in out


# ---------------------------------------------------------------------------
# piazza_get_feed
# ---------------------------------------------------------------------------


async def test_feed_by_nid(monkeypatch):
    monkeypatch.setattr(pz, "_call", _router({"user.status": STATUS, "network.get_my_feed": FEED}))
    out = json.loads(await PiazzaGetFeedTool().execute(course="l1hzqox6gb3293", limit=10))
    assert out["count"] == 2
    assert {p["nr"] for p in out["posts"]} == {6, 17}
    assert out["posts"][0]["snippet"] == "office hours & contacts"
    assert out["posts"][0]["url"] == "https://piazza.com/class/l1hzqox6gb3293/post/6"


async def test_feed_by_name(monkeypatch):
    monkeypatch.setattr(pz, "_call", _router({"user.status": STATUS, "network.get_my_feed": FEED}))
    out = json.loads(await PiazzaGetFeedTool().execute(course="ECE3700"))
    assert out["course"]["nid"] == "mffstjdd39v13k"


async def test_feed_query_filter(monkeypatch):
    monkeypatch.setattr(pz, "_call", _router({"user.status": STATUS, "network.get_my_feed": FEED}))
    out = json.loads(await PiazzaGetFeedTool().execute(course="l1hzqox6gb3293", query="humanities"))
    assert out["count"] == 1 and out["posts"][0]["nr"] == 17


async def test_feed_course_not_found(monkeypatch):
    monkeypatch.setattr(pz, "_call", _router({"user.status": STATUS}))
    out = json.loads(await PiazzaGetFeedTool().execute(course="nonexistent-xyz"))
    assert out["error"] == "course not found"
    assert len(out["available_courses"]) == 2


# ---------------------------------------------------------------------------
# piazza_get_post
# ---------------------------------------------------------------------------


async def test_get_post_by_cid(monkeypatch):
    monkeypatch.setattr(pz, "_call", _router({"user.status": STATUS, "content.get": POST}))
    out = json.loads(await PiazzaGetPostTool().execute(course="l1hzqox6gb3293", post="cid_b"))
    assert out["subject"] == "humanities credits"
    assert "16 credits" in out["answers"][0]["text"]
    assert out["answers"][0]["kind"] == "instructor"
    assert out["answers"][1]["kind"] == "student"
    assert out["followups"][0]["replies"] == ["yes", "depends"]
    assert out["url"] == "https://piazza.com/class/l1hzqox6gb3293/post/17"


async def test_get_post_by_number_resolves_via_feed(monkeypatch):
    monkeypatch.setattr(pz, "_call",
                        _router({"user.status": STATUS, "network.get_my_feed": FEED, "content.get": POST}))
    out = json.loads(await PiazzaGetPostTool().execute(course="l1hzqox6gb3293", post="17"))
    assert out["nr"] == 17
    assert out["cid"] == "cid_b"  # @17 resolved to its cid


async def test_get_post_number_not_in_feed(monkeypatch):
    monkeypatch.setattr(pz, "_call", _router({"user.status": STATUS, "network.get_my_feed": FEED}))
    out = json.loads(await PiazzaGetPostTool().execute(course="l1hzqox6gb3293", post="999"))
    assert "not found" in out["error"]
