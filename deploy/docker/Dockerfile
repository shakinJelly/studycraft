# syntax=docker/dockerfile:1.7

FROM oven/bun:1.3.12 AS webui-build

WORKDIR /src
COPY webui/package.json webui/bun.lock ./webui/
RUN cd webui && bun install --frozen-lockfile

COPY webui/ ./webui/
COPY nanobot/web/__init__.py ./nanobot/web/__init__.py
RUN cd webui && bun run build


FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS runtime

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bubblewrap \
        ca-certificates \
        gh \
        git \
        openssh-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md hatch_build.py ./
COPY nanobot/ ./nanobot/
COPY --from=webui-build /src/nanobot/web/dist/ ./nanobot/web/dist/

ENV NANOBOT_SKIP_WEBUI_BUILD=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
RUN uv pip install --system --no-cache .

RUN useradd -m -u 1000 -s /bin/bash nanobot \
    && mkdir -p /home/nanobot/.nanobot \
    && chown -R nanobot:nanobot /home/nanobot /app

COPY deploy/docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod 0755 /usr/local/bin/entrypoint.sh

USER nanobot
ENV HOME=/home/nanobot

EXPOSE 18790 8765

ENTRYPOINT ["entrypoint.sh"]
CMD ["gateway"]
