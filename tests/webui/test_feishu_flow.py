from __future__ import annotations

from pathlib import Path

from nanobot.session.manager import Session, SessionManager
from nanobot.webui.feishu_flow import feishu_information_flow_payload


def test_feishu_information_flow_reads_only_feishu_sessions(tmp_path: Path) -> None:
    sessions = SessionManager(tmp_path)
    feishu = Session(key="feishu:oc_group:om_root")
    feishu.add_message("user", "请同步本周的实验进展。")
    feishu.add_message("assistant", "已经整理好，稍后发到群里。")
    sessions.save(feishu)
    websocket = Session(key="websocket:browser")
    websocket.add_message("user", "This must not appear in the Feishu flow.")
    sessions.save(websocket)

    payload = feishu_information_flow_payload(sessions)

    assert payload["projectName"] == "飞书"
    assert payload["members"][0]["id"] == "feishu-member"
    assert [message["content"] for message in payload["messages"]] == [
        "已经整理好，稍后发到群里。",
        "请同步本周的实验进展。",
    ]
    assert all(message["source"] == "feishu" for message in payload["messages"])
    assert payload["results"]["topics"] == [{
        "id": "feishu-conversation-1",
        "title": "飞书会话 1",
        "summary": "2 条消息",
        "relatedMessageIds": [
            "feishu-b18b71133781-0",
            "feishu-b18b71133781-1",
        ],
    }]


def test_feishu_information_flow_is_empty_without_feishu_history(tmp_path: Path) -> None:
    payload = feishu_information_flow_payload(SessionManager(tmp_path))

    assert payload["messages"] == []
    assert payload["results"] == {"topics": [], "tasks": [], "timeline": []}
