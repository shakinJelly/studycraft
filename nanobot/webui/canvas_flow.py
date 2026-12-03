"""Read-only Canvas data adapter for the WebUI information flow."""

from __future__ import annotations

import html
import os
import re
from datetime import datetime
from typing import Any

import httpx

from nanobot.config.loader import load_config
from nanobot.security.network import validate_resolved_url, validate_url_target

_DEFAULT_BASE_URL = "https://oc.sjtu.edu.cn"
_MAX_COURSES = 20
_MAX_ITEMS = 80
_HTML_TAG_RE = re.compile(r"<[^>]+>")


class CanvasFlowError(ValueError):
    """A safe, user-facing Canvas information-flow error."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _text(value: Any) -> str:
    return str(value or "").strip()


def _plain_text(value: Any) -> str:
    text = " ".join(html.unescape(_HTML_TAG_RE.sub(" ", _text(value))).split())
    return re.sub(r"\s+([,.;:!?])", r"\1", text)


def _date_label(value: Any) -> str:
    raw = _text(value)
    if not raw:
        return ""
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).strftime("%m/%d %H:%M")
    except ValueError:
        return raw[:16]


def _is_upcoming(value: Any) -> bool:
    raw = _text(value)
    if not raw:
        return False
    try:
        due_at = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        # Keep an unparseable Canvas value visible rather than silently dropping it.
        return True
    if due_at.tzinfo is None:
        due_at = due_at.astimezone()
    return due_at > datetime.now(due_at.tzinfo)


def _request(client: httpx.Client, base_url: str, path: str, token: str, params: Any = None) -> list[dict[str, Any]]:
    url = f"{base_url}{path}"
    try:
        response = client.get(url, params=params, headers={"Authorization": f"Bearer {token}"})
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in {401, 403}:
            raise CanvasFlowError("Canvas connection was rejected. Update the access token in Settings.", status=502) from None
        raise CanvasFlowError("Canvas could not load the information flow. Try again shortly.", status=502) from None
    except httpx.HTTPError:
        raise CanvasFlowError("Canvas could not load the information flow. Check the Canvas URL and network.", status=502) from None
    safe, _reason = validate_resolved_url(str(response.url))
    if not safe:
        raise CanvasFlowError("Canvas redirected to an unsafe address.", status=502)
    try:
        data = response.json()
    except ValueError:
        raise CanvasFlowError("Canvas returned an invalid response.", status=502) from None
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def canvas_information_flow_payload() -> dict[str, Any]:
    """Build the UI's existing flow shape from the connected Canvas account."""

    canvas = load_config().tools.integrations.canvas
    token = _text(canvas.token) or _text(os.environ.get("CANVAS_ACCESS_TOKEN"))
    if not token:
        raise CanvasFlowError("Connect Canvas in Settings before loading its information flow.", status=409)
    base_url = (_text(canvas.base_url) or _text(os.environ.get("CANVAS_BASE_URL")) or _DEFAULT_BASE_URL).rstrip("/")
    safe, _reason = validate_url_target(base_url)
    if not safe:
        raise CanvasFlowError("The configured Canvas URL is not safe to access.", status=400)

    with httpx.Client(timeout=15.0, follow_redirects=False) as client:
        courses = _request(client, base_url, "/api/v1/courses", token, {
            "enrollment_state": "active", "include[]": "term", "per_page": _MAX_COURSES,
        })[:_MAX_COURSES]
        todos = _request(client, base_url, "/api/v1/users/self/todo", token, {"per_page": _MAX_ITEMS})[:_MAX_ITEMS]
        course_codes = [("context_codes[]", f"course_{course['id']}") for course in courses if course.get("id") is not None]
        announcements = _request(client, base_url, "/api/v1/announcements", token, course_codes + [("per_page", str(_MAX_ITEMS))])[:_MAX_ITEMS] if course_codes else []

    course_names = {
        str(course.get("id")): _text(course.get("name")) or _text(course.get("course_code"))
        for course in courses
    }
    messages: list[dict[str, Any]] = []
    tasks: list[dict[str, Any]] = []
    timeline: list[dict[str, Any]] = []
    course_message_ids: dict[str, list[str]] = {}

    for item in todos:
        assignment = item.get("assignment") if isinstance(item.get("assignment"), dict) else {}
        course = item.get("course") if isinstance(item.get("course"), dict) else {}
        assignment_id = _text(assignment.get("id"))
        name = _text(assignment.get("name")) or "Canvas assignment"
        course_id = _text(course.get("id"))
        course_name = _text(course.get("name")) or course_names.get(course_id, "Canvas")
        due_at = _text(assignment.get("due_at"))
        message_id = f"canvas-todo-{assignment_id or len(messages)}"
        content = f"{course_name}: {name}" + (f"，截止 { _date_label(due_at) }。" if due_at else "。")
        messages.append({
            "id": message_id, "createdAt": due_at or _text(item.get("created_at")) or datetime.now().astimezone().isoformat(),
            "authorId": "canvas", "messageType": "system", "source": "canvas", "category": "deadline",
            "content": content, "featured": True,
        })
        course_message_ids.setdefault(course_name, []).append(message_id)
        tasks.append({
            "id": f"canvas-assignment-{assignment_id or len(tasks)}", "title": name, "owner": course_name,
            "due": _date_label(due_at), "status": "pending", "source": "canvas", "relatedMessageIds": [message_id],
        })
        if _is_upcoming(due_at):
            timeline.append({
                "id": f"canvas-due-{assignment_id or len(timeline)}", "date": _date_label(due_at), "title": name,
                "description": f"{course_name} 截止事项", "relatedMessageIds": [message_id],
            })

    for item in announcements:
        announcement_id = _text(item.get("id"))
        context_code = _text(item.get("context_code"))
        course_id = context_code.removeprefix("course_")
        course_name = course_names.get(course_id, "Canvas")
        title = _text(item.get("title")) or "Course announcement"
        body = _plain_text(item.get("message"))
        message_id = f"canvas-announcement-{announcement_id or len(messages)}"
        messages.append({
            "id": message_id, "createdAt": _text(item.get("posted_at")) or datetime.now().astimezone().isoformat(),
            "authorId": "canvas", "messageType": "text", "source": "canvas", "category": "discussion",
            "content": f"{course_name}：{title}" + (f" — {body[:360]}" if body else ""), "featured": True,
        })
        course_message_ids.setdefault(course_name, []).append(message_id)

    messages.sort(key=lambda item: _text(item["createdAt"]), reverse=True)
    topics = [
        {"id": f"canvas-course-{index}", "title": name, "summary": f"{len(ids)} 条 Canvas 更新", "relatedMessageIds": ids}
        for index, (name, ids) in enumerate(course_message_ids.items())
    ]
    return {
        "projectName": "Canvas", "chatName": "Canvas 信息洪流", "dateRange": "最新 Canvas 更新",
        "members": [{"id": "canvas", "name": "Canvas", "role": "课程平台", "tone": "gold"}],
        "messages": messages, "results": {"topics": topics, "tasks": tasks, "timeline": timeline},
        "fetchedAt": int(datetime.now().timestamp() * 1000),
    }
