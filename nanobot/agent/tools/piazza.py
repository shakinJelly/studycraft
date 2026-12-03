"""Piazza course Q&A tools — list courses, read the feed, read a post thread.

Read-only access to the user's Piazza account via the browser **session cookie**
(configured from the WebUI under ``tools.integrations.piazza``). No password is
ever stored or requested: the user logs in on piazza.com in their own browser
and copies the request cookie string. The tool authenticates the same way the
browser does — cookie + CSRF token (which Piazza sets equal to the ``session_id``
cookie) against the ``/logic/api`` endpoint.

Piazza tends to fail through an outbound HTTP proxy, so requests use a **direct**
connection by default (``tools.integrations.piazza.use_proxy = false``). The host
is the fixed, hardcoded ``piazza.com`` — never user-controlled — so there is no
SSRF surface (same rationale as the Canvas tool's fixed ``oc.sjtu.edu.cn``).
"""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
from typing import Any
from urllib.parse import quote

from nanobot.agent.tools.base import Tool, tool_parameters
from nanobot.agent.tools.schema import IntegerSchema, StringSchema, tool_parameters_schema
from nanobot.webui.personal_runtime import personal_integration

_DEFAULT_BASE_URL = "https://piazza.com"
_MAX_CHARS = 12_000

# Piazza credentials resolved from the WebUI-configured integrations config are
# cached here at tool-load time (see _capture_piazza_config, called from each
# tool's enabled()). Env var PIAZZA_SESSION_COOKIE remains a fallback.
_PIAZZA_CFG: dict[str, Any] = {"cookie": "", "base_url": "", "use_proxy": False}
_PIAZZA_PERSONAL_RUNTIME = False


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _capture_piazza_config(ctx: Any) -> None:
    """Cache Piazza credentials from the loaded ToolsConfig (env stays a fallback)."""
    global _PIAZZA_PERSONAL_RUNTIME
    if getattr(ctx, "personal_runtime", False):
        # Personal credentials live in the request ContextVar only.  Keeping
        # them out of this module-level cache prevents cross-device leakage.
        _PIAZZA_PERSONAL_RUNTIME = True
        return
    try:
        piazza = ctx.config.integrations.piazza
    except AttributeError:
        return
    _PIAZZA_CFG["cookie"] = (piazza.session_cookie or "").strip()
    _PIAZZA_CFG["base_url"] = (piazza.base_url or "").strip()
    _PIAZZA_CFG["use_proxy"] = bool(getattr(piazza, "use_proxy", False))


def _cookie() -> str:
    personal, section = personal_integration("piazza")
    if personal:
        return (
            str(section.get("session_cookie") or "").strip()
            if isinstance(section, dict)
            else ""
        )
    return _PIAZZA_CFG["cookie"] or _env("PIAZZA_SESSION_COOKIE")


def _configured() -> bool:
    return _PIAZZA_PERSONAL_RUNTIME or bool(_cookie())


def _base_url() -> str:
    personal, section = personal_integration("piazza")
    if personal:
        configured = (
            str(section.get("base_url") or "").strip()
            if isinstance(section, dict)
            else ""
        )
        return (configured or _DEFAULT_BASE_URL).rstrip("/")
    return (_PIAZZA_CFG["base_url"] or _env("PIAZZA_BASE_URL") or _DEFAULT_BASE_URL).rstrip("/")


def _use_proxy() -> bool:
    personal, section = personal_integration("piazza")
    if personal:
        return bool(section.get("use_proxy", False)) if isinstance(section, dict) else False
    return bool(_PIAZZA_CFG["use_proxy"])


def _csrf_token(cookie: str) -> str:
    """Piazza's CSRF token equals the ``session_id`` cookie value."""
    m = re.search(r"(?:^|;\s*)session_id=([^;]+)", cookie)
    return m.group(1).strip() if m else ""


def _strip_html(text: str) -> str:
    """HTML → readable text (Piazza post/answer bodies are HTML)."""
    text = re.sub(r"<script[\s\S]*?</script>", "", text or "", flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", "", text, flags=re.I)
    text = re.sub(r"<(br|/p|/div|/tr|/li)\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _call(method: str, params: dict[str, Any]) -> Any:
    """POST one Piazza logic-API method; returns parsed JSON or an {"error": …} dict."""
    cookie = _cookie()
    if not cookie:
        return {"error": "Piazza is not connected (no session cookie in config or PIAZZA_SESSION_COOKIE)"}
    csrf = _csrf_token(cookie)
    if not csrf:
        return {"error": "Piazza cookie is missing the session_id value used as the CSRF token"}

    url = f"{_base_url()}/logic/api?method={method}"
    body = json.dumps({"method": method, "params": params})
    cmd = ["curl", "-sS", "--fail-with-body"]
    if not _use_proxy():
        cmd += ["--noproxy", "*"]  # Piazza is unreliable through a proxy
    cmd += [
        "-H", f"Cookie: {cookie}",
        "-H", "Content-Type: application/json",
        "-H", f"CSRF-Token: {csrf}",
        "-X", "POST", "--data", body, url,
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30
        )
    except subprocess.TimeoutExpired:
        return {"error": "Piazza API request timed out"}
    if result.returncode != 0:
        out = (result.stdout or result.stderr or "").strip()
        return {"error": "Piazza API request failed", "status": result.returncode, "body": out[:800]}
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"error": "Piazza API returned non-JSON (session may be expired — reconnect)",
                "body": result.stdout[:400]}
    if isinstance(data, dict) and data.get("error"):
        return {"error": f"Piazza API error: {data['error']}"}
    return (data or {}).get("result", data)


def _json_result(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _norm(value: Any) -> str:
    return re.sub(r"[^a-z0-9一-鿿]+", "", str(value or "").lower())


def _course_summary(net: dict[str, Any]) -> dict[str, Any]:
    return {
        "nid": net.get("id"),
        "name": _strip_html(net.get("name") or net.get("my_name") or ""),
        "term": net.get("term"),
        "course_number": net.get("course_number"),
        "school": net.get("school"),
    }


def _feed_item_summary(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "cid": item.get("id"),
        "nr": item.get("nr"),  # the @NN post number students see
        "type": item.get("type"),
        "subject": _strip_html(item.get("subject") or ""),
        "snippet": _strip_html(item.get("content_snipet") or "")[:280],
        "folders": item.get("folders"),
        "tags": item.get("tags"),
        "num_favorites": item.get("num_favorites"),
        "no_answer": item.get("no_answer_followup"),
        "modified": item.get("modified"),
    }


def _post_url(nid: str, nr: Any, cid: Any) -> str:
    post_ref = nr if nr is not None else cid
    return f"{_base_url()}/class/{quote(str(nid), safe='')}/post/{quote(str(post_ref), safe='')}"


def _find_course_nid(course: str) -> tuple[str | None, list[dict[str, Any]]]:
    """Resolve a course by nid, name, or number; returns (nid, all_course_summaries)."""
    status = _call("user.status", {})
    if isinstance(status, dict) and status.get("error"):
        return None, [status]
    nets = (status or {}).get("networks") or []
    summaries = [_course_summary(n) for n in nets if isinstance(n, dict)]
    wanted = _norm(course)
    for s in summaries:  # exact nid first
        if _norm(s["nid"]) == wanted:
            return s["nid"], summaries
    for s in summaries:  # then substring on name / number
        if wanted and (wanted in _norm(s["name"]) or wanted in _norm(s["course_number"])):
            return s["nid"], summaries
    return None, summaries


class _PiazzaTool(Tool):
    """Shared gating: enabled only when a session cookie is configured."""

    _scopes = {"core", "subagent"}

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_piazza_config(ctx)
        return _configured()

    @property
    def read_only(self) -> bool:
        return True


@tool_parameters(tool_parameters_schema())
class PiazzaListCoursesTool(_PiazzaTool):
    """List the Piazza courses (networks) the connected account is enrolled in."""

    @property
    def name(self) -> str:
        return "piazza_list_courses"

    @property
    def description(self) -> str:
        return (
            "List the Piazza courses the connected account can access, with each course's "
            "nid (network id), name, and term. Use this first to find the nid for a course, "
            "then pass it to piazza_get_feed."
        )

    async def execute(self, **kwargs: Any) -> str:
        nid, summaries = _find_course_nid("\x00never-matches")
        if summaries and isinstance(summaries[0], dict) and summaries[0].get("error"):
            return _json_result(summaries[0])
        return _json_result({"count": len(summaries), "courses": summaries})


@tool_parameters(
    tool_parameters_schema(
        required=["course"],
        course=StringSchema("Course nid (e.g. l1hzqox6gb3293), name, or course number fragment."),
        query=StringSchema("Optional text to filter posts by subject/snippet, e.g. 'homework 3'.", nullable=True),
        limit=IntegerSchema(description="Maximum posts to return, default 20.", minimum=1, maximum=100, nullable=True),
    )
)
class PiazzaGetFeedTool(_PiazzaTool):
    """List recent posts in a Piazza course feed."""

    @property
    def name(self) -> str:
        return "piazza_get_feed"

    @property
    def description(self) -> str:
        return (
            "List recent posts in a Piazza course feed (subject, @number, URL, folders, tags, snippet). "
            "Accepts a course nid, name, or number. Optionally filter by a text query. Use the "
            "returned cid or @number with piazza_get_post to read a full thread."
        )

    async def execute(self, course: str, query: str | None = None, limit: int | None = None) -> str:
        nid, summaries = _find_course_nid(course)
        if summaries and isinstance(summaries[0], dict) and summaries[0].get("error"):
            return _json_result(summaries[0])
        if not nid:
            return _json_result({"error": "course not found", "course_query": course,
                                 "available_courses": summaries})
        cap = max(1, min(int(limit or 20), 100))
        # Over-fetch when filtering so the text filter has candidates to match.
        fetch = 100 if query else cap
        result = _call("network.get_my_feed", {"nid": nid, "limit": fetch, "offset": 0})
        if isinstance(result, dict) and result.get("error"):
            return _json_result(result)
        feed = (result or {}).get("feed") or []
        items = []
        for item in feed:
            if not isinstance(item, dict):
                continue
            summary = _feed_item_summary(item)
            summary["url"] = _post_url(nid, summary.get("nr"), summary.get("cid"))
            items.append(summary)
        if query:
            wanted = _norm(query)
            items = [it for it in items
                     if wanted in _norm(it["subject"]) or wanted in _norm(it["snippet"])]
        return _json_result({
            "course": next((s for s in summaries if s["nid"] == nid), {"nid": nid}),
            "count": len(items[:cap]),
            "posts": items[:cap],
        })


@tool_parameters(
    tool_parameters_schema(
        required=["course", "post"],
        course=StringSchema("Course nid (e.g. l1hzqox6gb3293), name, or course number fragment."),
        post=StringSchema("Post cid (e.g. l1i0esjwex84jh) or the @number shown in Piazza (e.g. 6)."),
    )
)
class PiazzaGetPostTool(_PiazzaTool):
    """Read a full Piazza post thread: question, instructor/student answers, followups."""

    @property
    def name(self) -> str:
        return "piazza_get_post"

    @property
    def description(self) -> str:
        return (
            "Read a full Piazza thread by cid or by its @number: the original post plus the "
            "instructor answer, student answer, and followup discussions, as readable text. "
            "Returns the canonical Piazza post URL for citation. Pass the course nid/name "
            "and the post cid or number."
        )

    async def execute(self, course: str, post: str, **kwargs: Any) -> str:
        nid, summaries = _find_course_nid(course)
        if summaries and isinstance(summaries[0], dict) and summaries[0].get("error"):
            return _json_result(summaries[0])
        if not nid:
            return _json_result({"error": "course not found", "course_query": course,
                                 "available_courses": summaries})

        cid = (post or "").strip().lstrip("@")
        # A bare number is a post @number: resolve it to a cid via the feed.
        if cid.isdigit():
            feed = _call("network.get_my_feed", {"nid": nid, "limit": 100, "offset": 0})
            if isinstance(feed, dict) and feed.get("error"):
                return _json_result(feed)
            match = next((it for it in (feed or {}).get("feed", [])
                          if str(it.get("nr")) == cid), None)
            if not match:
                return _json_result({"error": f"post @{cid} not found in the first 100 feed items; "
                                              "pass the cid instead", "course_nid": nid})
            cid = match.get("id")

        data = _call("content.get", {"cid": cid, "nid": nid})
        if isinstance(data, dict) and data.get("error"):
            return _json_result(data)

        history = (data or {}).get("history") or []
        head = history[0] if history else {}
        answers, followups = [], []
        for child in (data or {}).get("children", []):
            if not isinstance(child, dict):
                continue
            ctype = child.get("type")
            if ctype in ("i_answer", "s_answer"):
                chist = (child.get("history") or [{}])[0]
                answers.append({
                    "kind": "instructor" if ctype == "i_answer" else "student",
                    "text": _strip_html(chist.get("content") or "")[:_MAX_CHARS],
                })
            elif ctype == "followup":
                sub = [_strip_html((f.get("subject") or f.get("text") or ""))[:800]
                       for f in child.get("children", []) if isinstance(f, dict)]
                followups.append({
                    "text": _strip_html(child.get("subject") or "")[:_MAX_CHARS],
                    "replies": [s for s in sub if s],
                })
        return _json_result({
            "course_nid": nid,
            "cid": cid,
            "nr": data.get("nr"),
            "type": data.get("type"),
            "status": data.get("status"),
            "subject": _strip_html(head.get("subject") or ""),
            "url": _post_url(nid, data.get("nr"), cid),
            "question": _strip_html(head.get("content") or "")[:_MAX_CHARS],
            "answers": answers,
            "followups": followups,
            "folders": data.get("folders"),
        })
