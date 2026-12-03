---
name: canvas
description: >-
  Query SJTU Canvas LMS courses, files, modules, pages, announcements,
  assignments, submissions, todos, and grades through the configured Canvas API
  token.
---

# Canvas LMS

Use this skill when the user asks about SJTU Canvas courses, course metadata,
courseware files, PDFs, modules, pages, announcements, assignments, exams,
homework, submissions, todos, grades, or scores.

## Tools

- Use `canvas_list_courses(query=...)` to find Canvas courses by id, course code,
  or name.
- Use `canvas_get_course(course=...)` to inspect one course.
- Use `canvas_get_grade(course=..., assignment=...)` to look up the configured
  user's grade for an assignment or exam.
- Use `canvas_list_files(course=..., query=...)` to list course files.
- Use `canvas_download_file(course=..., file=..., output_path=...)` to download
  a Canvas file into the active nanobot workspace. If `output_path` is omitted,
  the file is saved under `canvas-downloads/`.
- Use `canvas_list_assignments(course=..., query=...)` to list assignments and
  visible submission/grade summaries.
- Use `canvas_get_submission(course=..., assignment=...)` for detailed
  submission information.
- Use `canvas_list_modules(course=...)` and
  `canvas_list_module_items(course=..., module=...)` to inspect course structure.
- Use `canvas_list_pages(course=..., query=...)` and
  `canvas_get_page(course=..., page=...)` for Canvas wiki/pages.
- Use `canvas_list_announcements(course=..., start_date=..., end_date=...)` for
  course announcements.
- Use `canvas_list_todos(course=...)` for the configured user's Canvas todos.

## Examples

- "查一下 ECE2300J mid1 成绩" -> `canvas_get_grade(course="ECE2300J", assignment="mid1")`
- "列出我的 Canvas 课程" -> `canvas_list_courses()`
- "查询 ECE2300J 课程信息" -> `canvas_get_course(course="ECE2300J")`
- "下载 ECE2300J 的 EM-Ch5 课件" -> `canvas_download_file(course="ECE2300J", file="EM-Ch5")`
- "列出 ECE2300J 的所有 PDF" -> `canvas_list_files(course="ECE2300J", query=".pdf")`
- "ECE2300J 有哪些模块" -> `canvas_list_modules(course="ECE2300J")`
- "看一下 ECE2300J 的公告" -> `canvas_list_announcements(course="ECE2300J")`
