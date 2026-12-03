"""Transactional, owner-scoped projects. Code revisions and student data are independent."""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class BuilderError(ValueError):
    def __init__(self, message: str, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.code = code


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class BuilderStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        path.chmod(0o600)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
                active_revision TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS projects_owner ON projects(owner);
            CREATE TABLE IF NOT EXISTS revisions (
                id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                number INTEGER NOT NULL, title TEXT NOT NULL, html TEXT NOT NULL,
                summary TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE(project_id, number)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                owner TEXT NOT NULL, request_key TEXT NOT NULL, prompt TEXT NOT NULL,
                status TEXT NOT NULL, error TEXT, created_at TEXT NOT NULL,
                finished_at TEXT, usage TEXT NOT NULL DEFAULT '{}',
                UNIQUE(owner, request_key)
            );
            CREATE UNIQUE INDEX IF NOT EXISTS running_project ON runs(project_id) WHERE status='running';
            CREATE TABLE IF NOT EXISTS app_states (
                project_id TEXT PRIMARY KEY REFERENCES projects(id),
                data TEXT NOT NULL DEFAULT '{}', version INTEGER NOT NULL DEFAULT 0
            );
        """)
        with self.db:
            self.db.execute("UPDATE runs SET status='interrupted', error=?, finished_at=? WHERE status='running'",
                            ("服务已重新启动，本次生成未完成。请重试。", now()))

    def close(self) -> None:
        self.db.close()

    def project(self, owner: str, project_id: str) -> dict:
        row = self.db.execute("SELECT * FROM projects WHERE id=? AND owner=?", (project_id, owner)).fetchone()
        if not row:
            raise BuilderError("找不到这个项目，或你没有访问权限。", "not_found")
        return dict(row)

    def list_projects(self, owner: str) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT id,title,active_revision,created_at,updated_at FROM projects WHERE owner=? ORDER BY updated_at DESC", (owner,))]

    def create_project(self, owner: str, title: str) -> dict:
        if len(self.list_projects(owner)) >= 20:
            raise BuilderError("最多创建 20 个项目，请继续使用已有项目。", "limit")
        project_id = uuid.uuid4().hex
        stamp = now()
        with self.db:
            self.db.execute("INSERT INTO projects VALUES (?,?,?,NULL,?,?)", (project_id, owner, title[:80] or "新的学习工具", stamp, stamp))
            self.db.execute("INSERT INTO app_states(project_id) VALUES (?)", (project_id,))
        return self.snapshot(owner, project_id)

    def snapshot(self, owner: str, project_id: str) -> dict:
        project = self.project(owner, project_id)
        revisions = [dict(r) for r in self.db.execute(
            "SELECT id,number,title,summary,created_at FROM revisions WHERE project_id=? ORDER BY number DESC", (project_id,))]
        active = self.db.execute("SELECT * FROM revisions WHERE id=? AND project_id=?", (project['active_revision'], project_id)).fetchone()
        messages = [dict(r) for r in self.db.execute("SELECT * FROM messages WHERE project_id=? ORDER BY created_at, rowid", (project_id,))]
        run = self.db.execute("SELECT id,status,error,prompt,created_at FROM runs WHERE project_id=? ORDER BY rowid DESC LIMIT 1", (project_id,)).fetchone()
        return {"project": project, "revisions": revisions, "active": dict(active) if active else None,
                "messages": messages, "run": dict(run) if run else None}

    def previous_request(self, owner: str, request_key: str) -> dict | None:
        row = self.db.execute("SELECT * FROM runs WHERE owner=? AND request_key=?", (owner, request_key)).fetchone()
        return dict(row) if row else None

    def begin_run(self, owner: str, project_id: str, request_key: str, prompt: str, owner_limit: int, global_limit: int) -> dict:
        self.project(owner, project_id)
        old = self.previous_request(owner, request_key)
        if old:
            if old['project_id'] != project_id or old['prompt'] != prompt:
                raise BuilderError("重复请求标识与原请求不一致。", "conflict")
            return old
        if self.is_running(project_id):
            raise BuilderError("这个项目正在生成，请等它完成。", "busy")
        if self.db.execute("SELECT 1 FROM runs WHERE owner=? AND status='running'", (owner,)).fetchone():
            raise BuilderError("你已有一个生成任务，请等它完成。", "busy")
        today = now()[:10]
        used = self.db.execute("SELECT count(*) FROM runs WHERE owner=? AND created_at>=?", (owner, today)).fetchone()[0]
        total = self.db.execute("SELECT count(*) FROM runs WHERE created_at>=?", (today,)).fetchone()[0]
        if used >= owner_limit or total >= global_limit:
            raise BuilderError("今天的生成额度已用完，已有项目仍然可以使用。", "limit")
        run_id, stamp = uuid.uuid4().hex, now()
        with self.db:
            self.db.execute("INSERT INTO runs(id,project_id,owner,request_key,prompt,status,created_at) VALUES (?,?,?,?,?,'running',?)",
                            (run_id, project_id, owner, request_key, prompt, stamp))
            self.db.execute("INSERT INTO messages VALUES (?,?,?,?,?)", (uuid.uuid4().hex, project_id, "user", prompt, stamp))
            self.db.execute("UPDATE projects SET updated_at=? WHERE id=?", (stamp, project_id))
        return dict(self.db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())

    def is_running(self, project_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM runs WHERE project_id=? AND status='running'", (project_id,)).fetchone() is not None

    def monthly_model_cost(self) -> float:
        """Conservative Flash peak-price estimate; failures/running calls retain a $0.25 reservation."""
        rows = self.db.execute("SELECT status,usage FROM runs WHERE created_at>=?", (now()[:7],)).fetchall()
        cost = 0.0
        for row in rows:
            usage = json.loads(row['usage'])
            if row['status'] == 'completed' and usage.get('prompt_tokens') is not None:
                # Treat cache hits as full-price input, rounding only when displaying.
                cost += (usage.get('prompt_tokens', 0) * 0.30 + usage.get('completion_tokens', 0) * 1.20) / 1_000_000
            else:
                cost += 0.25
        return cost

    def finish_run(self, run_id: str, artifact: dict, usage: dict) -> None:
        run = self.db.execute("SELECT * FROM runs WHERE id=? AND status='running'", (run_id,)).fetchone()
        if not run:
            raise BuilderError("该生成任务已经结束。", "conflict")
        project_id, revision_id, stamp = run['project_id'], uuid.uuid4().hex, now()
        number = self.db.execute("SELECT COALESCE(MAX(number),0)+1 FROM revisions WHERE project_id=?", (project_id,)).fetchone()[0]
        with self.db:
            self.db.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?,?)",
                            (revision_id, project_id, number, artifact['title'], artifact['html'], artifact['summary'], stamp))
            self.db.execute("UPDATE projects SET title=?,active_revision=?,updated_at=? WHERE id=?", (artifact['title'], revision_id, stamp, project_id))
            self.db.execute("INSERT INTO messages VALUES (?,?,?,?,?)", (uuid.uuid4().hex, project_id, "assistant", artifact['summary'], stamp))
            self.db.execute("UPDATE runs SET status='completed',finished_at=?,usage=? WHERE id=?", (stamp, json.dumps(usage), run_id))

    def fail_run(self, run_id: str, message: str, status: str = "failed") -> None:
        with self.db:
            self.db.execute("UPDATE runs SET status=?,error=?,finished_at=? WHERE id=? AND status='running'", (status, message, now(), run_id))

    def restore(self, owner: str, project_id: str, revision_id: str) -> dict:
        self.project(owner, project_id)
        if self.is_running(project_id):
            raise BuilderError("生成期间暂时不能恢复版本。", "busy")
        revision = self.db.execute("SELECT * FROM revisions WHERE id=? AND project_id=?", (revision_id, project_id)).fetchone()
        if not revision:
            raise BuilderError("找不到这个版本。", "not_found")
        with self.db:
            self.db.execute("UPDATE projects SET active_revision=?,title=?,updated_at=? WHERE id=?", (revision_id, revision['title'], now(), project_id))
            self.db.execute("INSERT INTO messages VALUES (?,?,?,?,?)", (uuid.uuid4().hex, project_id, "system", f"已恢复版本 {revision['number']}，学习数据保持不变。", now()))
        return self.snapshot(owner, project_id)

    def load_state(self, owner: str, project_id: str) -> dict:
        self.project(owner, project_id)
        row = self.db.execute("SELECT * FROM app_states WHERE project_id=?", (project_id,)).fetchone()
        return {"data": json.loads(row['data']), "version": row['version']}

    def save_state(self, owner: str, project_id: str, data: Any, version: int) -> dict:
        self.project(owner, project_id)
        if not isinstance(data, dict) or not isinstance(version, int) or isinstance(version, bool):
            raise BuilderError("学习数据必须是 JSON 对象。")
        try:
            encoded = json.dumps(data, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise BuilderError("学习数据不是有效的 JSON。") from exc
        if len(encoded.encode()) > 65536:
            raise BuilderError("学习数据超过 64 KB，请减少内容。", "limit")
        with self.db:
            result = self.db.execute("UPDATE app_states SET data=?,version=version+1 WHERE project_id=? AND version=?", (encoded, project_id, version))
            if result.rowcount != 1:
                raise BuilderError("数据已在另一个页面更新，请刷新预览后重试。", "conflict")
        return {"version": version + 1}
