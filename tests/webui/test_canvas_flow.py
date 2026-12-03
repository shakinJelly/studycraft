from __future__ import annotations

from typing import Any

import pytest

from nanobot.config.schema import Config
from nanobot.webui import canvas_flow


class _Client:
    def __enter__(self) -> _Client:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_canvas_information_flow_reports_missing_connection(monkeypatch: Any) -> None:
    monkeypatch.setattr(canvas_flow, "load_config", Config)
    monkeypatch.delenv("CANVAS_ACCESS_TOKEN", raising=False)

    with pytest.raises(canvas_flow.CanvasFlowError) as raised:
        canvas_flow.canvas_information_flow_payload()

    assert raised.value.status == 409
    assert raised.value.message == "Connect Canvas in Settings before loading its information flow."


def test_canvas_information_flow_normalizes_todos_and_announcements(
    monkeypatch: Any,
) -> None:
    config = Config()
    config.tools.integrations.canvas.token = "canvas-test-token"
    config.tools.integrations.canvas.base_url = "https://canvas.example.edu"
    monkeypatch.setattr(canvas_flow, "load_config", lambda: config)
    monkeypatch.setattr(canvas_flow, "validate_url_target", lambda _url: (True, ""))
    monkeypatch.setattr(canvas_flow.httpx, "Client", lambda **_kwargs: _Client())

    def request(_client: object, _base: str, path: str, _token: str, _params: object = None) -> list[dict[str, Any]]:
        if path == "/api/v1/courses":
            return [{"id": 42, "name": "Distributed Systems", "course_code": "CS401"}]
        if path == "/api/v1/users/self/todo":
            return [{
                "assignment": {"id": 7, "name": "Lab report", "due_at": "2026-08-10T15:00:00Z"},
                "course": {"id": 42, "name": "Distributed Systems"},
            }]
        assert path == "/api/v1/announcements"
        return [{
            "id": 9,
            "context_code": "course_42",
            "title": "Week 6 update",
            "message": "<p>Read <strong>chapter 4</strong>.</p>",
            "posted_at": "2026-08-05T02:00:00Z",
        }]

    monkeypatch.setattr(canvas_flow, "_request", request)

    payload = canvas_flow.canvas_information_flow_payload()

    assert payload["projectName"] == "Canvas"
    assert payload["members"] == [{"id": "canvas", "name": "Canvas", "role": "课程平台", "tone": "gold"}]
    assert payload["results"]["tasks"] == [{
        "id": "canvas-assignment-7",
        "title": "Lab report",
        "owner": "Distributed Systems",
        "due": "08/10 15:00",
        "status": "pending",
        "source": "canvas",
        "relatedMessageIds": ["canvas-todo-7"],
    }]
    assert any("Read chapter 4." in message["content"] for message in payload["messages"])
    assert payload["results"]["timeline"][0]["date"] == "08/10 15:00"


def test_canvas_information_flow_hides_expired_timeline_items(monkeypatch: Any) -> None:
    config = Config()
    config.tools.integrations.canvas.token = "canvas-test-token"
    config.tools.integrations.canvas.base_url = "https://canvas.example.edu"
    monkeypatch.setattr(canvas_flow, "load_config", lambda: config)
    monkeypatch.setattr(canvas_flow, "validate_url_target", lambda _url: (True, ""))
    monkeypatch.setattr(canvas_flow.httpx, "Client", lambda **_kwargs: _Client())

    def request(_client: object, _base: str, path: str, _token: str, _params: object = None) -> list[dict[str, Any]]:
        if path == "/api/v1/courses":
            return [{"id": 42, "name": "Distributed Systems"}]
        if path == "/api/v1/users/self/todo":
            return [{
                "assignment": {"id": 7, "name": "Expired report", "due_at": "2000-01-01T00:00:00Z"},
                "course": {"id": 42, "name": "Distributed Systems"},
            }]
        return []

    monkeypatch.setattr(canvas_flow, "_request", request)

    assert canvas_flow.canvas_information_flow_payload()["results"]["timeline"] == []
