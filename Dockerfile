# napkin as a self-hosted remote server: MCP over streamable HTTP at /mcp,
# the viewer at /, state (access key, OAuth tokens, boards) in /data.
#
#   docker build -t napkin .
#   docker run -d -p 8765:8765 -v napkin:/data \
#     -e NAPKIN_PUBLIC_URL=https://napkin.example.org napkin
#   docker logs <container>    # prints the access key on first start
#
# See docs/hosts.md for connecting clients.

FROM node:22-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
COPY web/renderer/package.json renderer/
COPY web/viewer/package.json viewer/
RUN npm ci
COPY web/ ./
RUN npm run build


FROM python:3.13-slim-trixie

# TeX Live without the full scheme: LaTeX, TikZ, circuitikz, pgfplots, standalone,
# mylatexformat and dvisvgm. pandoc turns document prose into LaTeX for PDF export.
RUN apt-get update && apt-get install -y --no-install-recommends \
        texlive-latex-base texlive-latex-recommended texlive-latex-extra \
        texlive-pictures texlive-fonts-recommended lmodern dvisvgm pandoc \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/venv
COPY server/pyproject.toml server/uv.lock server/
RUN cd server && uv sync --frozen --no-dev --no-install-project
COPY components components
COPY parts parts
COPY docs docs
COPY server server
COPY --from=web /src/web/renderer/dist web/renderer/dist
COPY --from=web /src/web/viewer/dist web/viewer/dist
RUN cd server && uv sync --frozen --no-dev

RUN useradd --system --create-home --home-dir /home/napkin napkin \
    && mkdir /data && chown napkin /data
USER napkin
ENV PATH=/app/venv/bin:$PATH NAPKIN_STATE=/data/state NAPKIN_CACHE=/data/cache
VOLUME /data
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz')"
CMD ["napkin", "serve", "--http", "--host", "0.0.0.0", "--port", "8765"]
