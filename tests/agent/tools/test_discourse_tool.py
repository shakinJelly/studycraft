"""Tests for the Discourse tools (nanobot/agent/tools/discourse.py).

Network is mocked via `_get_json`, so these run without cookies or live access.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import nanobot.agent.tools.discourse as dc
from nanobot.agent.tools.discourse import (
    DiscourseListSitesTool,
    DiscourseReadTopicTool,
    DiscourseSearchTool,
)

SEARCH = {
    "topics": [
        {"id": 102301, "title": "转专业流程卡住", "slug": "transfer", "category_id": 5,
         "posts_count": 82, "tags": ["转专业"]},
        {"id": 3507, "title": "转专业后半流程", "slug": "transfer-2", "category_id": 5,
         "posts_count": 18, "tags": []},
    ],
    "posts": [
        {"topic_id": 102301, "blurb": "申请已提交几天，一直卡在<b>教学秘书</b>", "post_number": 1},
        {"topic_id": 3507, "blurb": "转专业结果出来后填了确认表", "post_number": 1},
    ],
    "categories": [{"id": 5, "name": "学业"}],
}

TOPIC = {
    "title": "转专业流程卡住",
    "slug": "transfer",
    "category_id": 5,
    "tags": ["转专业"],
    "posts_count": 82,
    "post_stream": {"posts": [
        {"post_number": 1, "username": "alice", "name": "Alice",
         "cooked": "<p>申请已提交几天，一直<b>卡住</b></p>", "created_at": "2024-01-01"},
        {"post_number": 2, "username": "bob", "name": "Bob",
         "cooked": "<p>联系教务处试试</p>", "created_at": "2024-01-02"},
    ]},
}


def _router(mapping):
    def fake(site, path):
        for key, val in mapping.items():
            if key in path:
                return val
        return {"error": f"unexpected path {path}"}
    return fake


def _ctx(sites):
    objs = [SimpleNamespace(name=n, base_url=b, session_cookie=c, use_proxy=False)
            for (n, b, c) in sites]
    return SimpleNamespace(config=SimpleNamespace(integrations=SimpleNamespace(discourse_sites=objs)))


def _mk(cls, ctx):
    """Match the real loader: enabled(ctx) populates the site cache, then create(ctx)."""
    cls.enabled(ctx)
    return cls.create(ctx)


SHUIYUAN = ("shuiyuan", "https://shuiyuan.sjtu.edu.cn", "_forum_session=abc")


# ---------------------------------------------------------------------------
# Gating / site resolution
# ---------------------------------------------------------------------------


def test_disabled_without_any_cookie():
    assert DiscourseSearchTool.enabled(_ctx([("shuiyuan", "https://s.x", "")])) is False


def test_enabled_with_cookie():
    assert DiscourseSearchTool.enabled(_ctx([SHUIYUAN])) is True


def test_resolve_site_by_name_host_and_default():
    DiscourseSearchTool.enabled(_ctx([SHUIYUAN, ("gcac", "https://gcac.example.org", "_t=z")]))
    assert dc._resolve_site("shuiyuan")["name"] == "shuiyuan"
    assert dc._resolve_site("gcac.example.org")["name"] == "gcac"  # by host
    assert dc._resolve_site("https://shuiyuan.sjtu.edu.cn/x")["name"] == "shuiyuan"  # by url
    assert dc._resolve_site("nope") is None
    # two sites + no hint -> ambiguous -> None
    assert dc._resolve_site(None) is None


def test_resolve_single_site_default():
    DiscourseSearchTool.enabled(_ctx([SHUIYUAN]))
    assert dc._resolve_site(None)["name"] == "shuiyuan"  # only one -> default


def test_topic_id_parsing():
    f = DiscourseReadTopicTool._topic_id
    assert f("478136") == "478136"
    assert f("https://shuiyuan.sjtu.edu.cn/t/some-slug/478136/3") == "478136"
    assert f("https://x/t/478136") == "478136"
    assert f("not-a-topic") is None


# ---------------------------------------------------------------------------
# list_sites
# ---------------------------------------------------------------------------


async def test_list_sites():
    tool = _mk(DiscourseListSitesTool, _ctx([SHUIYUAN, ("gcac", "https://gcac.x", "_t=z")]))
    out = json.loads(await tool.execute())
    assert out["count"] == 2
    assert {f["name"] for f in out["forums"]} == {"shuiyuan", "gcac"}


# ---------------------------------------------------------------------------
# search
# ---------------------------------------------------------------------------


async def test_search_groups_topics_with_excerpts(monkeypatch):
    tool = _mk(DiscourseSearchTool, _ctx([SHUIYUAN]))
    monkeypatch.setattr(dc, "_get_json", _router({"/search.json": SEARCH}))
    out = json.loads(await tool.execute(query="转专业 流程"))
    assert out["forum"] == "shuiyuan" and out["count"] == 2
    top = out["topics"][0]
    assert top["topic_id"] == 102301
    assert top["category"] == "学业"
    assert "教学秘书" in top["excerpt"] and "<b>" not in top["excerpt"]  # html stripped
    assert top["url"].endswith("/t/transfer/102301")


async def test_search_respects_max_results(monkeypatch):
    tool = _mk(DiscourseSearchTool, _ctx([SHUIYUAN]))
    monkeypatch.setattr(dc, "_get_json", _router({"/search.json": SEARCH}))
    out = json.loads(await tool.execute(query="x", max_results=1))
    assert out["count"] == 1


async def test_search_unknown_site(monkeypatch):
    tool = _mk(DiscourseSearchTool, _ctx([SHUIYUAN, ("gcac", "https://gcac.x", "_t=z")]))
    out = json.loads(await tool.execute(query="x", site="unknown"))
    assert out["error"] == "no matching connected Discourse forum"
    assert "shuiyuan" in out["connected_forums"]


async def test_search_surfaces_expired_session(monkeypatch):
    tool = _mk(DiscourseSearchTool, _ctx([SHUIYUAN]))
    monkeypatch.setattr(dc, "_get_json",
                        _router({"/search.json": {"error": "session may be expired"}}))
    out = json.loads(await tool.execute(query="x"))
    assert "expired" in out["error"]


# ---------------------------------------------------------------------------
# read_topic
# ---------------------------------------------------------------------------


async def test_read_topic_by_id(monkeypatch):
    tool = _mk(DiscourseReadTopicTool, _ctx([SHUIYUAN]))
    monkeypatch.setattr(dc, "_get_json", _router({"/t/102301.json": TOPIC}))
    out = json.loads(await tool.execute(topic="102301"))
    assert out["title"] == "转专业流程卡住"
    assert out["posts_shown"] == 2
    assert out["posts"][0]["username"] == "alice"
    assert "卡住" in out["posts"][0]["text"] and "<b>" not in out["posts"][0]["text"]


async def test_read_topic_by_url(monkeypatch):
    tool = _mk(DiscourseReadTopicTool, _ctx([SHUIYUAN]))
    monkeypatch.setattr(dc, "_get_json", _router({"/t/478136.json": TOPIC}))
    out = json.loads(await tool.execute(
        topic="https://shuiyuan.sjtu.edu.cn/t/transfer/478136/2"))
    assert out["topic_id"] == 478136


async def test_read_topic_bad_id(monkeypatch):
    tool = _mk(DiscourseReadTopicTool, _ctx([SHUIYUAN]))
    out = json.loads(await tool.execute(topic="garbage"))
    assert "could not parse" in out["error"]
