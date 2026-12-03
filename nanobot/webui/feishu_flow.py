"""Read-only Feishu conversation adapter for the WebUI information flow."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from nanobot.session.manager import SessionManager

_MAX_SESSIONS = 20
_MAX_MESSAGES = 160


def _text(value: Any) -> str:
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, list):
        parts = [
            str(item.get("text", "")).strip()
            for item in value
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        return " ".join(part for part in parts if part)
    return ""


def _message_id(session_key: str, index: int) -> str:
    digest = hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:12]
    return f"feishu-{digest}-{index}"


def feishu_information_flow_payload(session_manager: SessionManager) -> dict[str, Any]:
    """Build the information-flow shape from persisted Feishu bot conversations.

    The Feishu long-connection API only delivers messages addressed to the bot.
    Its durable session history is therefore the complete local record this
    gateway is authorized to present; no Feishu credential is exposed or sent
    to the browser.
    """
    session_rows = [
        row for row in session_manager.list_sessions()
        if isinstance(row.get("key"), str) and row["key"].startswith("feishu:")
    ][:_MAX_SESSIONS]

    messages: list[dict[str, Any]] = []
    conversation_messages: dict[str, list[str]] = {}
    for conversation_index, row in enumerate(session_rows, start=1):
        key = str(row["key"])
        session = session_manager.get_or_create(key)
        ids: list[str] = []
        for index, entry in enumerate(session.messages):
            role = entry.get("role")
            content = _text(entry.get("content"))
            if role not in {"user", "assistant"} or not content or entry.get("_command"):
                continue
            message_id = _message_id(key, index)
            ids.append(message_id)
            messages.append({
                "id": message_id,
                "createdAt": _text(entry.get("timestamp")) or str(row.get("updated_at") or datetime.now().astimezone().isoformat()),
                "authorId": "feishu-member" if role == "user" else "gcbot",
                "messageType": "text",
                "source": "feishu",
                "category": "discussion",
                "content": content,
                "threadId": f"feishu-conversation-{conversation_index}",
                "featured": True,
            })
        if ids:
            conversation_messages[f"feishu-conversation-{conversation_index}"] = ids

    messages.sort(key=lambda item: str(item["createdAt"]), reverse=True)
    messages = messages[:_MAX_MESSAGES]
    visible_ids = {message["id"] for message in messages}
    topics = [
        {
            "id": conversation_id,
            "title": f"飞书会话 {index}",
            "summary": f"{len([message_id for message_id in ids if message_id in visible_ids])} 条消息",
            "relatedMessageIds": [message_id for message_id in ids if message_id in visible_ids],
        }
        for index, (conversation_id, ids) in enumerate(conversation_messages.items(), start=1)
        if any(message_id in visible_ids for message_id in ids)
    ]
    return {
        "projectName": "飞书",
        "chatName": "飞书信息洪流",
        "dateRange": "最近飞书对话",
        "members": [
            {"id": "feishu-member", "name": "飞书成员", "role": "协作消息", "tone": "blue"},
            {"id": "gcbot", "name": "GCbot", "role": "智能助手", "tone": "violet"},
        ],
        "messages": messages,
        "results": {"topics": topics, "tasks": [], "timeline": []},
        "fetchedAt": int(datetime.now().timestamp() * 1000),
    }
