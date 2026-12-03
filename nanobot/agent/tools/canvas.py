"""Canvas LMS tools for SJTU course, file, assignment, and grade lookup."""
from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.parse
from pathlib import Path
from typing import Any

from nanobot.agent.tools.base import Tool, tool_parameters
from nanobot.agent.tools.path_utils import resolve_workspace_path
from nanobot.agent.tools.schema import IntegerSchema, StringSchema, tool_parameters_schema
from nanobot.security.workspace_access import current_tool_workspace
from nanobot.webui.personal_runtime import personal_integration

_DEFAULT_BASE_URL = "https://oc.sjtu.edu.cn"
_MAX_PAGES = 20
_PER_PAGE = 100
_DOWNLOAD_DIR = "canvas-downloads"


# Canvas credentials resolved from the WebUI-configured integrations config are
# cached here at tool-load time (see _capture_canvas_config, called from each
# tool's enabled()/create()). Env vars remain a fallback for backward compat.
_CANVAS_CFG: dict[str, str] = {"token": "", "base_url": ""}
_CANVAS_PERSONAL_RUNTIME = False


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _capture_canvas_config(ctx: Any) -> None:
    """Cache Canvas credentials from the loaded ToolsConfig (env stays a fallback)."""
    global _CANVAS_PERSONAL_RUNTIME
    if getattr(ctx, "personal_runtime", False):
        # Personal credentials are supplied through the request ContextVar.  Never
        # copy them into this process-global compatibility cache: doing so would
        # make another device (or Feishu) inherit the last-created runtime.
        _CANVAS_PERSONAL_RUNTIME = True
        return
    try:
        canvas = ctx.config.integrations.canvas
    except AttributeError:
        return
    _CANVAS_CFG["token"] = (canvas.token or "").strip()
    _CANVAS_CFG["base_url"] = (canvas.base_url or "").strip()


def _canvas_token() -> str:
    personal, section = personal_integration("canvas")
    if personal:
        return str(section.get("token") or "").strip() if isinstance(section, dict) else ""
    # Config first, then env fallback for backward compatibility.
    return _CANVAS_CFG["token"] or _env("CANVAS_ACCESS_TOKEN")


def _canvas_configured() -> bool:
    return _CANVAS_PERSONAL_RUNTIME or bool(_canvas_token())


def _base_url() -> str:
    personal, section = personal_integration("canvas")
    if personal:
        configured = str(section.get("base_url") or "").strip() if isinstance(section, dict) else ""
        return (configured or _DEFAULT_BASE_URL).rstrip("/")
    return (_CANVAS_CFG["base_url"] or _env("CANVAS_BASE_URL") or _DEFAULT_BASE_URL).rstrip("/")


def _normalize(value: Any) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(value or "").lower())


def _request_json(path: str, params: dict[str, Any] | None = None) -> Any:
    token = _canvas_token()
    if not token:
        return {"error": "Canvas is not connected (no token in config or CANVAS_ACCESS_TOKEN)"}

    query = urllib.parse.urlencode(params or {}, doseq=True)
    url = f"{_base_url()}{path}"
    if query:
        url = f"{url}?{query}"

    result = subprocess.run(
        [
            "curl",
            "-sS",
            "--fail-with-body",
            "-H",
            f"Authorization: Bearer {token}",
            url,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    if result.returncode != 0:
        body = result.stdout.strip() or result.stderr.strip()
        return {
            "error": "Canvas API request failed",
            "status": result.returncode,
            "body": body[:1000],
        }
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return {
            "error": "Canvas API returned non-JSON response",
            "body": result.stdout[:1000],
        }


def _download(path: str, target: Path) -> dict[str, Any]:
    token = _canvas_token()
    if not token:
        return {"error": "Canvas is not connected (no token in config or CANVAS_ACCESS_TOKEN)"}

    url = path if path.startswith("http://") or path.startswith("https://") else f"{_base_url()}{path}"
    target.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            "curl",
            "-sS",
            "--fail-with-body",
            "-L",
            "-H",
            f"Authorization: Bearer {token}",
            url,
            "-o",
            str(target),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if result.returncode != 0:
        body = result.stdout.strip() or result.stderr.strip()
        return {
            "error": "Canvas file download failed",
            "status": result.returncode,
            "body": body[:1000],
        }
    return {
        "path": str(target),
        "size": target.stat().st_size if target.exists() else None,
    }


def _paged(path: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    base_params = dict(params or {})
    for page in range(1, _MAX_PAGES + 1):
        data = _request_json(path, base_params | {"per_page": _PER_PAGE, "page": page})
        if isinstance(data, dict) and data.get("error"):
            return [data]
        if not isinstance(data, list) or not data:
            break
        rows.extend(item for item in data if isinstance(item, dict))
        if len(data) < _PER_PAGE:
            break
    return rows


def _course_summary(course: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": course.get("id"),
        "name": course.get("name"),
        "course_code": course.get("course_code"),
        "workflow_state": course.get("workflow_state"),
        "term": (course.get("term") or {}).get("name"),
    }


def _file_summary(file: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": file.get("id"),
        "display_name": file.get("display_name"),
        "filename": file.get("filename"),
        "size": file.get("size"),
        "content_type": file.get("content-type") or file.get("content_type"),
        "created_at": file.get("created_at"),
        "updated_at": file.get("updated_at"),
        "locked_for_user": file.get("locked_for_user"),
        "url": file.get("url"),
    }


def _assignment_summary(assignment: dict[str, Any]) -> dict[str, Any]:
    submission = assignment.get("submission") or {}
    return {
        "assignment_id": assignment.get("id"),
        "name": assignment.get("name"),
        "points_possible": assignment.get("points_possible"),
        "due_at": assignment.get("due_at"),
        "html_url": assignment.get("html_url"),
        "submission": {
            "workflow_state": submission.get("workflow_state"),
            "score": submission.get("score"),
            "grade": submission.get("grade"),
            "submitted_at": submission.get("submitted_at"),
            "graded_at": submission.get("graded_at"),
            "late": submission.get("late"),
            "missing": submission.get("missing"),
            "excused": submission.get("excused"),
        },
        "score_statistics": assignment.get("score_statistics"),
    }


def _module_summary(module: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": module.get("id"),
        "name": module.get("name"),
        "position": module.get("position"),
        "workflow_state": module.get("workflow_state"),
        "unlock_at": module.get("unlock_at"),
        "require_sequential_progress": module.get("require_sequential_progress"),
        "items_count": module.get("items_count"),
        "state": module.get("state"),
    }


def _module_item_summary(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item.get("id"),
        "title": item.get("title"),
        "type": item.get("type"),
        "content_id": item.get("content_id"),
        "position": item.get("position"),
        "indent": item.get("indent"),
        "html_url": item.get("html_url"),
        "url": item.get("url"),
        "completion_requirement": item.get("completion_requirement"),
    }


def _page_summary(page: dict[str, Any], *, include_body: bool = False) -> dict[str, Any]:
    out = {
        "page_id": page.get("page_id"),
        "url": page.get("url"),
        "title": page.get("title"),
        "created_at": page.get("created_at"),
        "updated_at": page.get("updated_at"),
        "published": page.get("published"),
        "editing_roles": page.get("editing_roles"),
        "html_url": page.get("html_url"),
    }
    if include_body:
        out["body"] = page.get("body")
    return out


def _announcement_summary(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item.get("id"),
        "title": item.get("title"),
        "message": item.get("message"),
        "posted_at": item.get("posted_at"),
        "delayed_post_at": item.get("delayed_post_at"),
        "html_url": item.get("html_url"),
        "user_name": item.get("user_name"),
    }


def _todo_summary(item: dict[str, Any]) -> dict[str, Any]:
    assignment = item.get("assignment") or {}
    course = item.get("course") or {}
    return {
        "type": item.get("type"),
        "ignore": item.get("ignore"),
        "ignore_permanently": item.get("ignore_permanently"),
        "html_url": item.get("html_url"),
        "course": _course_summary(course) if course else None,
        "assignment": {
            "id": assignment.get("id"),
            "name": assignment.get("name"),
            "due_at": assignment.get("due_at"),
            "points_possible": assignment.get("points_possible"),
        }
        if assignment
        else None,
    }


def _list_courses(query: str | None = None) -> list[dict[str, Any]]:
    courses = _paged("/api/v1/courses", {"include[]": ["term"]})
    if not query:
        return courses
    wanted = _normalize(query)
    return [
        course
        for course in courses
        if wanted in _normalize(course.get("id"))
        or wanted in _normalize(course.get("name"))
        or wanted in _normalize(course.get("course_code"))
        or wanted in _normalize(course.get("sis_course_id"))
    ]


def _find_course(course: str) -> dict[str, Any] | None:
    matches = _list_courses(course)
    if not matches:
        return None
    wanted = _normalize(course)
    exact = [
        item
        for item in matches
        if wanted
        in {
            _normalize(item.get("id")),
            _normalize(item.get("course_code")),
            _normalize(item.get("name")),
        }
    ]
    return (exact or matches)[0]


def _find_assignment(course_id: int | str, assignment: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    assignments = _paged(
        f"/api/v1/courses/{course_id}/assignments",
        {"include[]": ["submission", "score_statistics"]},
    )
    wanted = _normalize(assignment)
    matches = [
        item
        for item in assignments
        if wanted in _normalize(item.get("name")) or _normalize(item.get("name")) in wanted
    ]
    if not matches:
        return None, assignments
    exact = [item for item in matches if _normalize(item.get("name")) == wanted]
    return (exact or matches)[0], assignments


def _find_file(course_id: int | str, file: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    files = _paged(f"/api/v1/courses/{course_id}/files", {"sort": "name"})
    wanted = _normalize(file)
    matches = [
        item
        for item in files
        if wanted in {
            _normalize(item.get("id")),
            _normalize(item.get("display_name")),
            _normalize(item.get("filename")),
        }
        or wanted in _normalize(item.get("display_name"))
        or wanted in _normalize(item.get("filename"))
    ]
    if not matches:
        return None, files
    exact = [
        item
        for item in matches
        if wanted
        in {
            _normalize(item.get("id")),
            _normalize(item.get("display_name")),
            _normalize(item.get("filename")),
        }
    ]
    return (exact or matches)[0], files


def _list_modules(course_id: int | str) -> list[dict[str, Any]]:
    return _paged(f"/api/v1/courses/{course_id}/modules")


def _find_module(course_id: int | str, module: str | None) -> dict[str, Any] | None:
    modules = _list_modules(course_id)
    if not module:
        return modules[0] if modules else None
    wanted = _normalize(module)
    matches = [
        item
        for item in modules
        if wanted in _normalize(item.get("id")) or wanted in _normalize(item.get("name"))
    ]
    if not matches:
        return None
    exact = [
        item
        for item in matches
        if wanted in {_normalize(item.get("id")), _normalize(item.get("name"))}
    ]
    return (exact or matches)[0]


def _list_pages(course_id: int | str) -> list[dict[str, Any]]:
    return _paged(f"/api/v1/courses/{course_id}/pages", {"sort": "title", "order": "asc"})


def _find_page(course_id: int | str, page: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    pages = _list_pages(course_id)
    wanted = _normalize(page)
    matches = [
        item
        for item in pages
        if wanted in _normalize(item.get("url")) or wanted in _normalize(item.get("title"))
    ]
    if not matches:
        return None, pages
    exact = [
        item
        for item in matches
        if wanted in {_normalize(item.get("url")), _normalize(item.get("title"))}
    ]
    return (exact or matches)[0], pages


def _safe_filename(value: str) -> str:
    name = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", "_", value).strip().strip(".")
    return name or "canvas-file"


def _json_result(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _limit(items: list[dict[str, Any]], limit: int | None) -> list[dict[str, Any]]:
    if limit is None:
        limit = 50
    return items[: max(1, min(int(limit), 200))]


class _CanvasWorkspaceTool(Tool):
    """Canvas tool that needs the active nanobot workspace."""

    def __init__(self, *, workspace: Path | None = None, restrict_to_workspace: bool = False) -> None:
        self.workspace = workspace
        self.restrict_to_workspace = restrict_to_workspace

    @classmethod
    def create(cls, ctx: Any) -> Tool:
        return cls(
            workspace=Path(ctx.workspace),
            restrict_to_workspace=ctx.config.restrict_to_workspace,
        )

    def _resolve_output_path(self, filename: str, output_path: str | None = None) -> Path:
        access = current_tool_workspace(
            self.workspace,
            restrict_to_workspace=self.restrict_to_workspace,
        )
        workspace = access.project_path or self.workspace or Path.cwd()
        default_relative = f"{_DOWNLOAD_DIR}/{_safe_filename(filename)}"
        return resolve_workspace_path(
            output_path or default_relative,
            workspace=workspace,
            allowed_dir=workspace,
        )


@tool_parameters(
    tool_parameters_schema(
        query=StringSchema(
            "Optional course id, code, or name fragment to filter by, for example ECE2300J.",
            nullable=True,
        ),
    )
)
class CanvasListCoursesTool(Tool):
    """List courses visible to the configured Canvas token."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_list_courses"

    @property
    def description(self) -> str:
        return (
            "List courses visible to the configured Canvas LMS account. "
            "Use this for SJTU Canvas course lookup by course id, code, or name."
        )

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, query: str | None = None) -> str:
        courses = _list_courses(query)
        if courses and courses[0].get("error"):
            return _json_result(courses[0])
        return _json_result(
            {
                "base_url": _base_url(),
                "count": len(courses),
                "courses": [_course_summary(course) for course in courses],
            }
        )


@tool_parameters(
    tool_parameters_schema(
        required=["course"],
        course=StringSchema("Canvas course id, code, or name fragment, for example ECE2300J."),
    )
)
class CanvasGetCourseTool(Tool):
    """Get one Canvas course by id, code, or name."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_get_course"

    @property
    def description(self) -> str:
        return "Get Canvas LMS course details by course id, course code, or course name."

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, course: str) -> str:
        found = _find_course(course)
        if not found:
            candidates = [_course_summary(item) for item in _list_courses()[:20]]
            return _json_result(
                {
                    "error": "course not found",
                    "query": course,
                    "candidate_courses": candidates,
                }
            )
        course_id = found.get("id")
        data = _request_json(
            f"/api/v1/courses/{course_id}",
            {"include[]": ["term", "teachers", "permissions"]},
        )
        if isinstance(data, dict) and data.get("error"):
            return _json_result(data)
        return _json_result(
            {
                "course": _course_summary(data),
                "teachers": [
                    {"id": teacher.get("id"), "display_name": teacher.get("display_name")}
                    for teacher in data.get("teachers", [])
                    if isinstance(teacher, dict)
                ],
                "permissions": data.get("permissions"),
            }
        )


@tool_parameters(
    tool_parameters_schema(
        required=["course", "assignment"],
        course=StringSchema("Canvas course id, code, or name fragment, for example ECE2300J."),
        assignment=StringSchema("Assignment or exam name, for example Mid1, midterm, or homework 1."),
    )
)
class CanvasGetGradeTool(Tool):
    """Get the configured user's grade for one Canvas assignment."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_get_grade"

    @property
    def description(self) -> str:
        return (
            "Look up the configured Canvas user's grade for a course assignment or exam. "
            "Use this when the user asks for Canvas grades such as 'ECE2300J mid1 成绩'."
        )

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, course: str, assignment: str) -> str:
        found_course = _find_course(course)
        if not found_course:
            return _json_result(
                {
                    "error": "course not found",
                    "course_query": course,
                    "matching_courses": [],
                }
            )

        found_assignment, assignments = _find_assignment(found_course["id"], assignment)
        if not found_assignment:
            return _json_result(
                {
                    "error": "assignment not found",
                    "course": _course_summary(found_course),
                    "assignment_query": assignment,
                    "available_assignments": [
                        {
                            "assignment_id": item.get("id"),
                            "name": item.get("name"),
                            "points_possible": item.get("points_possible"),
                            "due_at": item.get("due_at"),
                        }
                        for item in assignments
                        if not item.get("error")
                    ],
                }
            )

        return _json_result(
            {
                "course": _course_summary(found_course),
                "assignment": _assignment_summary(found_assignment),
            }
        )


@tool_parameters(
    tool_parameters_schema(
        required=["course"],
        course=StringSchema("Canvas course id, code, or name fragment, for example ECE2300J."),
        query=StringSchema("Optional filename fragment to filter by, for example Ch5 or Quiz1.", nullable=True),
        limit=IntegerSchema(description="Maximum files to return, default 50.", minimum=1, maximum=200, nullable=True),
    )
)
class CanvasListFilesTool(Tool):
    """List files visible in a Canvas course."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_list_files"

    @property
    def description(self) -> str:
        return "List downloadable files in a Canvas course, optionally filtered by filename."

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, course: str, query: str | None = None, limit: int | None = None) -> str:
        found_course = _find_course(course)
        if not found_course:
            return _json_result({"error": "course not found", "course_query": course})
        files = _paged(f"/api/v1/courses/{found_course['id']}/files", {"sort": "name"})
        if files and files[0].get("error"):
            return _json_result(files[0])
        if query:
            wanted = _normalize(query)
            files = [
                item
                for item in files
                if wanted in _normalize(item.get("display_name"))
                or wanted in _normalize(item.get("filename"))
                or wanted in _normalize(item.get("id"))
            ]
        return _json_result(
            {
                "course": _course_summary(found_course),
                "count": len(files),
                "files": [_file_summary(item) for item in _limit(files, limit)],
            }
        )


@tool_parameters(
    tool_parameters_schema(
        required=["course", "file"],
        course=StringSchema("Canvas course id, code, or name fragment, for example ECE2300J."),
        file=StringSchema("Canvas file id or filename fragment."),
        output_path=StringSchema(
            "Optional workspace-relative output path. Defaults to canvas-downloads/<filename>.",
            nullable=True,
        ),
    )
)
class CanvasDownloadFileTool(_CanvasWorkspaceTool):
    """Download a Canvas course file into the nanobot workspace."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_download_file"

    @property
    def description(self) -> str:
        return (
            "Download a Canvas course file by file id or filename fragment into the active nanobot "
            "workspace. Use this when the user asks to download Canvas course PDFs or courseware."
        )

    async def execute(self, course: str, file: str, output_path: str | None = None) -> str:
        found_course = _find_course(course)
        if not found_course:
            return _json_result({"error": "course not found", "course_query": course})
        found_file, files = _find_file(found_course["id"], file)
        if not found_file:
            return _json_result(
                {
                    "error": "file not found",
                    "course": _course_summary(found_course),
                    "file_query": file,
                    "available_files": [_file_summary(item) for item in _limit(files, 50)],
                }
            )
        filename = str(
            found_file.get("filename")
            or found_file.get("display_name")
            or f"canvas-file-{found_file.get('id')}"
        )
        target = self._resolve_output_path(filename, output_path)
        download_url = found_file.get("url") or f"/files/{found_file['id']}/download"
        downloaded = _download(str(download_url), target)
        if downloaded.get("error"):
            return _json_result(downloaded)
        return _json_result(
            {
                "course": _course_summary(found_course),
                "file": _file_summary(found_file),
                "download": downloaded,
            }
        )


@tool_parameters(
    tool_parameters_schema(
        required=["course"],
        course=StringSchema("Canvas course id, code, or name fragment, for example ECE2300J."),
        query=StringSchema("Optional assignment name fragment, for example mid, quiz, or homework.", nullable=True),
        limit=IntegerSchema(description="Maximum assignments to return, default 50.", minimum=1, maximum=200, nullable=True),
    )
)
class CanvasListAssignmentsTool(Tool):
    """List Canvas assignments for a course."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_list_assignments"

    @property
    def description(self) -> str:
        return "List Canvas course assignments, including the configured user's submission/grade when available."

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, course: str, query: str | None = None, limit: int | None = None) -> str:
        found_course = _find_course(course)
        if not found_course:
            return _json_result({"error": "course not found", "course_query": course})
        assignments = _paged(
            f"/api/v1/courses/{found_course['id']}/assignments",
            {"include[]": ["submission", "score_statistics"]},
        )
        if assignments and assignments[0].get("error"):
            return _json_result(assignments[0])
        if query:
            wanted = _normalize(query)
            assignments = [item for item in assignments if wanted in _normalize(item.get("name"))]
        return _json_result(
            {
                "course": _course_summary(found_course),
                "count": len(assignments),
                "assignments": [_assignment_summary(item) for item in _limit(assignments, limit)],
            }
        )


@tool_parameters(
    tool_parameters_schema(
        required=["course"],
        course=StringSchema("Canvas course id, code, or name fragment, for example ECE2300J."),
        limit=IntegerSchema(description="Maximum modules to return, default 50.", minimum=1, maximum=200, nullable=True),
    )
)
class CanvasListModulesTool(Tool):
    """List Canvas modules for a course."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_list_modules"

    @property
    def description(self) -> str:
        return "List Canvas course modules, useful for understanding the course structure."

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, course: str, limit: int | None = None) -> str:
        found_course = _find_course(course)
        if not found_course:
            return _json_result({"error": "course not found", "course_query": course})
        modules = _list_modules(found_course["id"])
        if modules and modules[0].get("error"):
            return _json_result(modules[0])
        return _json_result(
            {
                "course": _course_summary(found_course),
                "count": len(modules),
                "modules": [_module_summary(item) for item in _limit(modules, limit)],
            }
        )


@tool_parameters(
    tool_parameters_schema(
        required=["course"],
        course=StringSchema("Canvas course id, code, or name fragment, for example ECE2300J."),
        module=StringSchema("Optional module id or name fragment. If omitted, returns items from all modules.", nullable=True),
        limit=IntegerSchema(description="Maximum items to return, default 100.", minimum=1, maximum=200, nullable=True),
    )
)
class CanvasListModuleItemsTool(Tool):
    """List Canvas module items for one or all course modules."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_list_module_items"

    @property
    def description(self) -> str:
        return "List Canvas module items such as files, assignments, pages, quizzes, and external URLs."

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, course: str, module: str | None = None, limit: int | None = None) -> str:
        found_course = _find_course(course)
        if not found_course:
            return _json_result({"error": "course not found", "course_query": course})
        modules = [_find_module(found_course["id"], module)] if module else _list_modules(found_course["id"])
        modules = [item for item in modules if item]
        if module and not modules:
            return _json_result({"error": "module not found", "course": _course_summary(found_course), "module_query": module})
        rows: list[dict[str, Any]] = []
        for module_row in modules:
            items = _paged(
                f"/api/v1/courses/{found_course['id']}/modules/{module_row['id']}/items",
                {"include[]": ["content_details"]},
            )
            for item in items:
                if item.get("error"):
                    continue
                rows.append({"module": _module_summary(module_row), "item": _module_item_summary(item)})
        return _json_result(
            {
                "course": _course_summary(found_course),
                "count": len(rows),
                "items": _limit(rows, limit or 100),
            }
        )


@tool_parameters(
    tool_parameters_schema(
        required=["course"],
        course=StringSchema("Canvas course id, code, or name fragment, for example ECE2300J."),
        query=StringSchema("Optional page title or URL fragment.", nullable=True),
        limit=IntegerSchema(description="Maximum pages to return, default 50.", minimum=1, maximum=200, nullable=True),
    )
)
class CanvasListPagesTool(Tool):
    """List Canvas wiki/pages for a course."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_list_pages"

    @property
    def description(self) -> str:
        return "List Canvas course pages so a page can be selected and read."

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, course: str, query: str | None = None, limit: int | None = None) -> str:
        found_course = _find_course(course)
        if not found_course:
            return _json_result({"error": "course not found", "course_query": course})
        pages = _list_pages(found_course["id"])
        if pages and pages[0].get("error"):
            return _json_result(pages[0])
        if query:
            wanted = _normalize(query)
            pages = [
                item
                for item in pages
                if wanted in _normalize(item.get("title")) or wanted in _normalize(item.get("url"))
            ]
        return _json_result(
            {
                "course": _course_summary(found_course),
                "count": len(pages),
                "pages": [_page_summary(item) for item in _limit(pages, limit)],
            }
        )


@tool_parameters(
    tool_parameters_schema(
        required=["course", "page"],
        course=StringSchema("Canvas course id, code, or name fragment, for example ECE2300J."),
        page=StringSchema("Canvas page URL slug or title fragment."),
    )
)
class CanvasGetPageTool(Tool):
    """Read one Canvas course page."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_get_page"

    @property
    def description(self) -> str:
        return "Read a Canvas course page body by page title or URL slug."

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, course: str, page: str) -> str:
        found_course = _find_course(course)
        if not found_course:
            return _json_result({"error": "course not found", "course_query": course})
        found_page, pages = _find_page(found_course["id"], page)
        if not found_page:
            return _json_result(
                {
                    "error": "page not found",
                    "course": _course_summary(found_course),
                    "page_query": page,
                    "available_pages": [_page_summary(item) for item in _limit(pages, 50)],
                }
            )
        page_url = urllib.parse.quote(str(found_page["url"]), safe="")
        data = _request_json(f"/api/v1/courses/{found_course['id']}/pages/{page_url}")
        if isinstance(data, dict) and data.get("error"):
            return _json_result(data)
        return _json_result({"course": _course_summary(found_course), "page": _page_summary(data, include_body=True)})


@tool_parameters(
    tool_parameters_schema(
        required=["course"],
        course=StringSchema("Canvas course id, code, or name fragment, for example ECE2300J."),
        start_date=StringSchema("Optional ISO date/time lower bound, for example 2026-07-01.", nullable=True),
        end_date=StringSchema("Optional ISO date/time upper bound, for example 2026-07-31.", nullable=True),
        limit=IntegerSchema(description="Maximum announcements to return, default 50.", minimum=1, maximum=200, nullable=True),
    )
)
class CanvasListAnnouncementsTool(Tool):
    """List course announcements."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_list_announcements"

    @property
    def description(self) -> str:
        return "List Canvas course announcements, optionally bounded by start/end date."

    @property
    def read_only(self) -> bool:
        return True

    async def execute(
        self,
        course: str,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int | None = None,
    ) -> str:
        found_course = _find_course(course)
        if not found_course:
            return _json_result({"error": "course not found", "course_query": course})
        params: dict[str, Any] = {"context_codes[]": [f"course_{found_course['id']}"]}
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        announcements = _paged("/api/v1/announcements", params)
        if announcements and announcements[0].get("error"):
            return _json_result(announcements[0])
        return _json_result(
            {
                "course": _course_summary(found_course),
                "count": len(announcements),
                "announcements": [
                    _announcement_summary(item) for item in _limit(announcements, limit)
                ],
            }
        )


@tool_parameters(
    tool_parameters_schema(
        course=StringSchema("Optional course id, code, or name fragment to filter todos.", nullable=True),
        limit=IntegerSchema(description="Maximum todos to return, default 50.", minimum=1, maximum=200, nullable=True),
    )
)
class CanvasListTodosTool(Tool):
    """List the configured user's Canvas todo items."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_list_todos"

    @property
    def description(self) -> str:
        return "List the configured Canvas user's todo items and optionally filter by course."

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, course: str | None = None, limit: int | None = None) -> str:
        todos = _paged("/api/v1/users/self/todo")
        if todos and todos[0].get("error"):
            return _json_result(todos[0])
        if course:
            found_course = _find_course(course)
            if not found_course:
                return _json_result({"error": "course not found", "course_query": course})
            todos = [
                item
                for item in todos
                if str((item.get("course") or {}).get("id")) == str(found_course["id"])
            ]
            course_payload = _course_summary(found_course)
        else:
            course_payload = None
        return _json_result(
            {
                "course": course_payload,
                "count": len(todos),
                "todos": [_todo_summary(item) for item in _limit(todos, limit)],
            }
        )


@tool_parameters(
    tool_parameters_schema(
        required=["course", "assignment"],
        course=StringSchema("Canvas course id, code, or name fragment, for example ECE2300J."),
        assignment=StringSchema("Assignment, quiz, homework, or exam name/id."),
    )
)
class CanvasGetSubmissionTool(Tool):
    """Get the configured user's submission details for one assignment."""

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        _capture_canvas_config(ctx)
        return _canvas_configured()

    @property
    def name(self) -> str:
        return "canvas_get_submission"

    @property
    def description(self) -> str:
        return "Get the configured Canvas user's submission details for an assignment or exam."

    @property
    def read_only(self) -> bool:
        return True

    async def execute(self, course: str, assignment: str) -> str:
        found_course = _find_course(course)
        if not found_course:
            return _json_result({"error": "course not found", "course_query": course})
        found_assignment, assignments = _find_assignment(found_course["id"], assignment)
        if not found_assignment:
            return _json_result(
                {
                    "error": "assignment not found",
                    "course": _course_summary(found_course),
                    "assignment_query": assignment,
                    "available_assignments": [
                        {
                            "assignment_id": item.get("id"),
                            "name": item.get("name"),
                            "points_possible": item.get("points_possible"),
                            "due_at": item.get("due_at"),
                        }
                        for item in assignments
                        if not item.get("error")
                    ],
                }
            )
        data = _request_json(
            f"/api/v1/courses/{found_course['id']}/assignments/{found_assignment['id']}/submissions/self",
            {"include[]": ["submission_comments", "rubric_assessment", "submission_history"]},
        )
        if isinstance(data, dict) and data.get("error"):
            data = found_assignment.get("submission") or data
        return _json_result(
            {
                "course": _course_summary(found_course),
                "assignment": {
                    "assignment_id": found_assignment.get("id"),
                    "name": found_assignment.get("name"),
                    "points_possible": found_assignment.get("points_possible"),
                    "due_at": found_assignment.get("due_at"),
                    "html_url": found_assignment.get("html_url"),
                },
                "submission": data,
            }
        )
