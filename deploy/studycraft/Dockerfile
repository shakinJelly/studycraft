# syntax=docker/dockerfile:1.7
FROM oven/bun:1.3.12 AS frontend
WORKDIR /src
COPY webui/package.json webui/bun.lock ./webui/
RUN cd webui && bun install --frozen-lockfile
COPY webui/ ./webui/
RUN cd webui && bun run build:studycraft

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app
COPY pyproject.toml uv.lock hatch_build.py README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY nanobot/ ./nanobot/
COPY deploy/studycraft/entrypoint.py /app/entrypoint.py
COPY --from=frontend /src/nanobot/web/dist/ ./nanobot/web/dist/
ENV NANOBOT_SKIP_WEBUI_BUILD=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN uv sync --locked --no-dev --no-editable \
    && useradd -m -u 1000 studycraft \
    && mkdir -p /var/data/studycraft \
    && chown -R studycraft:studycraft /var/data/studycraft
ENV STUDYCRAFT_HOST=0.0.0.0 STUDYCRAFT_DATA_DIR=/var/data/studycraft
USER studycraft
EXPOSE 10000
CMD ["/app/.venv/bin/python", "/app/entrypoint.py"]
