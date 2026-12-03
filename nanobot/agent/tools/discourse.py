"""Discourse forum tools — relevance search + topic reading across forums.

Read-only access to one or more Discourse forums (e.g. shuiyuan.sjtu.edu.cn,
GCAC) configured under ``tools.integrations.discourse_sites``. Auth is the
browser **session cookie** per site (no password stored).

Why this exists: reading a forum's page HTML and grepping for exact keywords
misses relevant discussions. Discourse ships a real relevance-ranked full-text
search (``/search.json``) with stemming and blurbs — these tools use it, so the
agent can discover project-related threads by concept, not literal keyword.

Each request hits the configured, fixed forum host — never a user-controlled
URL — so there is no SSRF surface (same rationale as the Canvas/Piazza tools).
Forums often fail through a proxy, so requests default to a direct connection
(``use_proxy = false``).
"""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
from typing import Any
from urllib.parse import quote, urlparse

from nanobot.agent.tools.base import Tool, tool_parameters
from nanobot.agent.tools.schema import IntegerSchema, StringSchema, tool_parameters_schema
from nanobot.webui.personal_runtime import personal_integration

_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) nanobot"
_MAX_CHARS = 12_000

# Sites resolved from the loaded ToolsConfig, cached at tool-load time (see
# _capture_discourse_config, called from each tool's enabled()). Keyed by lower
# name -> {"name","base_url","cookie","use_proxy"}. Env var
# DISCOURSE_SESSION_COOKIE + DISCOURSE_BASE_URL are a single-site fallback.
_SITES: dict[str, dict[str, Any]] = {}
_DISCOURSE_PERSONAL_RUNTIME = False


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _capture_discourse_config(ctx: Any) -> None:
    global _DISCOURSE_PERSONAL_RUNTIME
    if getattr(ctx, "personal_runtime", False):
        # Request-local personal credentials must never replace the global
        # Discourse cache used by the admin/Feishu runtime.
        _DISCOURSE_PERSONAL_RUNTIME = True
        return
    _SITES.clear()
    try:
        sites = list(ctx.config.integrations.discourse_sites)
    except AttributeError:
        sites = []
    for site in sites:
        name = (getattr(site, "name", "") or "").strip()
        cookie = (getattr(site, "session_cookie", "") or "").strip()
        base = (getattr(site, "base_url", "") or "").strip().rstrip("/")
        if not name or not base:
            continue
        _SITES[name.lower()] = {
            "name": name, "base_url": base, "cookie": cookie,
            "use_proxy": bool(getattr(site, "use_proxy", False)),
        }
    # Single-site env fallback (no config sites configured).
    if not _SITES:
        env_cookie, env_base = _env("DISCOURSE_SESSION_COOKIE"), _env("DISCOURSE_BASE_URL")
        if env_cookie and env_base:
            host = urlparse(env_base).hostname or "discourse"
            name = host.split(".")[0]
            _SITES[name.lower()] = {
                "name": name, "base_url": env_base.rstrip("/"),
                "cookie": env_cookie, "use_proxy": False,
            }


def _configured() -> bool:
    return _DISCOURSE_PERSONAL_RUNTIME or any(s["cookie"] for s in _SITES.values())


def _active_sites() -> list[dict[str, Any]]:
    personal, section = personal_integration("discourse_sites")
    if not personal:
        return list(_SITES.values())
    if not isinstance(section, list):
        return []
    return [
        {
            "name": str(row.get("name") or ""),
            "base_url": str(row.get("base_url") or "").rstrip("/"),
            "cookie": str(row.get("session_cookie") or ""),
            "use_proxy": bool(row.get("use_proxy", False)),
        }
        for row in section
        if isinstance(row, dict)
    ]


def _resolve_site(site: str | None) -> dict[str, Any] | None:
    usable = [s for s in _active_sites() if s["cookie"]]
    if not usable:
        return None
    if not site:
        return usable[0] if len(usable) == 1 else None
    wanted = site.strip().lower()
    for s in usable:  # by name
        if s["name"].lower() == wanted:
            return s
    host = (urlparse(site).hostname or wanted).lower()  # by host / base_url
    for s in usable:
        if (urlparse(s["base_url"]).hostname or "").lower() == host:
            return s
    for s in usable:  # loose contains
        if wanted in s["name"].lower() or wanted in s["base_url"].lower():
            return s
    return None


def _strip_html(text: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", "", text or "", flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", "", text, flags=re.I)
    text = re.sub(r"<(br|/p|/div|/li|/tr|/h[1-6])\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _get_json(site: dict[str, Any], path: str) -> Any:
    """GET a Discourse JSON endpoint; returns parsed JSON or an {"error": …} dict."""
    url = f"{site['base_url']}{path}"
    cmd = ["curl", "-sS", "--fail-with-body"]
    if not site["use_proxy"]:
        cmd += ["--noproxy", "*"]
    cmd += ["-H", f"Cookie: {site['cookie']}", "-H", f"User-Agent: {_UA}",
            "-H", "Accept: application/json", url]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30
        )
    except subprocess.TimeoutExpired:
        return {"error": "Discourse request timed out"}
    if result.returncode != 0:
        out = (result.stdout or result.stderr or "").strip()
        # Discourse returns HTML login page (not JSON) when the cookie is stale.
        if out.lstrip().startswith("<"):
            return {"error": "Discourse returned a login page — the session cookie may be expired; reconnect"}
        return {"error": "Discourse request failed", "status": result.returncode, "body": out[:600]}
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"error": "Discourse returned non-JSON (session may be expired — reconnect)",
                "body": result.stdout[:300]}


def _json_result(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _topic_url(base_url: str, slug: str | None, topic_id: Any) -> str:
    return f"{base_url}/t/{slug or 'topic'}/{topic_id}"


class _DiscourseTool(Tool):
    _scopes = {"core", "subagent"}

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_discourse_config(ctx)
        return _configured()

    @property
    def read_only(self) -> bool:
        return True

    def _no_site(self, site: str | None) -> str:
        names = ", ".join(sorted(s["name"] for s in _active_sites() if s["cookie"])) or "none"
        return _json_result({
            "error": "no matching connected Discourse forum",
            "requested": site,
            "connected_forums": names,
            "hint": "Pass one of the connected forum names, or connect it in Settings → Integrations.",
        })


@tool_parameters(tool_parameters_schema())
class DiscourseListSitesTool(_DiscourseTool):
    """List the connected Discourse forums the agent can search/read."""

    @property
    def name(self) -> str:
        return "discourse_list_sites"

    @property
    def description(self) -> str:
        return (
            "List the connected Discourse forums (name + URL) available for search and "
            "reading, e.g. shuiyuan or GCAC. Call this to discover which forum names to "
            "pass to discourse_search / discourse_read_topic."
        )

    async def execute(self, **kwargs: Any) -> str:
        forums = [{"name": s["name"], "base_url": s["base_url"]}
                  for s in _active_sites() if s["cookie"]]
        return _json_result({"count": len(forums), "forums": forums})


@tool_parameters(
    tool_parameters_schema(
        required=["query"],
        query=StringSchema(
            "What to look for, in natural language or keywords. Results are relevance-"
            "ranked (stemmed full-text), so search by concept — you do NOT need the exact "
            "wording used in posts. Discourse operators work too (e.g. 'in:title', "
            "'category:xxx', '#tag', 'order:latest')."
        ),
        site=StringSchema("Forum name (e.g. shuiyuan). Optional if only one is connected.", nullable=True),
        max_results=IntegerSchema(description="Max topics to return, default 15.", minimum=1, maximum=50, nullable=True),
    )
)
class DiscourseSearchTool(_DiscourseTool):
    """Relevance-ranked full-text search across a Discourse forum."""

    @property
    def name(self) -> str:
        return "discourse_search"

    @property
    def description(self) -> str:
        return (
            "Search a connected Discourse forum (e.g. shuiyuan, GCAC) with its relevance-"
            "ranked full-text engine and return the matching topics: title, category, tags, "
            "a matching excerpt, reply count, and the topic id/URL to open with "
            "discourse_read_topic. Prefer natural-language/conceptual queries; the ranking "
            "surfaces related discussions even when the exact keywords differ. If the first "
            "query is too narrow, retry with broader or alternative wording."
        )

    async def execute(self, query: str, site: str | None = None, max_results: int | None = None) -> str:
        target = _resolve_site(site)
        if target is None:
            return self._no_site(site)
        cap = max(1, min(int(max_results or 15), 50))
        data = _get_json(target, f"/search.json?q={quote(query)}")
        if isinstance(data, dict) and data.get("error"):
            return _json_result({**data, "forum": target["name"]})

        topics = {t.get("id"): t for t in (data.get("topics") or []) if isinstance(t, dict)}
        cats = {c.get("id"): c.get("name") for c in (data.get("categories") or []) if isinstance(c, dict)}
        # Posts carry the matching blurb; group by topic, keep the best-ranked first.
        results: list[dict[str, Any]] = []
        seen: set[Any] = set()
        for post in (data.get("posts") or []):
            if not isinstance(post, dict):
                continue
            tid = post.get("topic_id")
            if tid in seen or tid not in topics:
                continue
            seen.add(tid)
            topic = topics[tid]
            results.append({
                "topic_id": tid,
                "title": _strip_html(topic.get("title") or topic.get("fancy_title") or ""),
                "category": cats.get(topic.get("category_id")),
                "tags": topic.get("tags") or None,
                "reply_count": topic.get("posts_count"),
                "excerpt": _strip_html(post.get("blurb") or "")[:400],
                "url": _topic_url(target["base_url"], topic.get("slug"), tid),
            })
            if len(results) >= cap:
                break
        # Topics with no post blurb (title-only hits) — append any remainder.
        for tid, topic in topics.items():
            if len(results) >= cap:
                break
            if tid in seen:
                continue
            seen.add(tid)
            results.append({
                "topic_id": tid,
                "title": _strip_html(topic.get("title") or ""),
                "category": cats.get(topic.get("category_id")),
                "tags": topic.get("tags") or None,
                "reply_count": topic.get("posts_count"),
                "excerpt": "",
                "url": _topic_url(target["base_url"], topic.get("slug"), tid),
            })
        return _json_result({
            "forum": target["name"],
            "query": query,
            "count": len(results),
            "topics": results,
            "hint": "Open a topic with discourse_read_topic(site, topic=<topic_id or url>).",
        })


@tool_parameters(
    tool_parameters_schema(
        required=["topic"],
        topic=StringSchema("Topic id (e.g. 478136) or full topic URL from a search result."),
        site=StringSchema("Forum name (e.g. shuiyuan). Optional if only one is connected.", nullable=True),
        max_posts=IntegerSchema(description="Max posts to include, default 20.", minimum=1, maximum=100, nullable=True),
    )
)
class DiscourseReadTopicTool(_DiscourseTool):
    """Read a Discourse topic: the original post and replies, as readable text."""

    @property
    def name(self) -> str:
        return "discourse_read_topic"

    @property
    def description(self) -> str:
        return (
            "Read a Discourse topic thread by id or URL: the original post plus replies, "
            "with author, post number, and text (HTML stripped). Use after discourse_search "
            "to read a promising thread. Returns the canonical topic URL for citation. "
            "Long topics are truncated to the first N posts."
        )

    @staticmethod
    def _topic_id(raw: str) -> str | None:
        raw = (raw or "").strip()
        if raw.isdigit():
            return raw
        # Accept /t/slug/<id> or /t/<id>[/post] URLs.
        m = re.search(r"/t/(?:[^/]+/)?(\d+)", raw)
        return m.group(1) if m else None

    async def execute(self, topic: str, site: str | None = None, max_posts: int | None = None) -> str:
        target = _resolve_site(site)
        if target is None:
            return self._no_site(site)
        tid = self._topic_id(topic)
        if not tid:
            return _json_result({"error": "could not parse a topic id", "topic": topic})
        cap = max(1, min(int(max_posts or 20), 100))
        data = _get_json(target, f"/t/{tid}.json?print=true")
        if isinstance(data, dict) and data.get("error"):
            return _json_result({**data, "forum": target["name"]})

        posts = ((data.get("post_stream") or {}).get("posts")) or []
        rendered = []
        total = 0
        for post in posts[:cap]:
            if not isinstance(post, dict):
                continue
            text = _strip_html(post.get("cooked") or "")
            total += len(text)
            if total > _MAX_CHARS:
                text = text[: max(0, _MAX_CHARS - (total - len(text)))]
            rendered.append({
                "post_number": post.get("post_number"),
                "username": post.get("username"),
                "name": post.get("name"),
                "created_at": post.get("created_at"),
                "text": text,
            })
            if total > _MAX_CHARS:
                break
        return _json_result({
            "forum": target["name"],
            "topic_id": int(tid),
            "title": _strip_html(data.get("title") or ""),
            "category_id": data.get("category_id"),
            "tags": data.get("tags") or None,
            "posts_count": data.get("posts_count"),
            "url": _topic_url(target["base_url"], data.get("slug"), tid),
            "posts_shown": len(rendered),
            "posts": rendered,
        })
