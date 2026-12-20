# Stage 1: Build React + TypeScript frontend
FROM node:22-alpine AS frontend-builder

WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# Stage 2: Minimal Python 3.13 runtime serving API, WebSocket, and frontend/dist
FROM python:3.13-slim AS runtime

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    DIPLOMACY_HOST=0.0.0.0 \
    DIPLOMACY_PORT=8000 \
    DIPLOMACY_DB_PATH=/data/diplomacy.db \
    DIPLOMACY_FRONTEND_DIST=/app/frontend/dist

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/ ./backend/
COPY frontend/src/assets/map_mapping.json ./frontend/src/assets/map_mapping.json
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

ARG APP_UID=10001
ARG APP_GID=10001

RUN groupadd --system --gid "${APP_GID}" appuser && \
    useradd --system --uid "${APP_UID}" --gid appuser --home-dir /app appuser && \
    mkdir -p /data && \
    chown -R appuser:appuser /app /data

USER appuser

VOLUME ["/data"]
EXPOSE 8000

CMD [".venv/bin/python", "-m", "backend.main"]
