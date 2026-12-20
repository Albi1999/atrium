# syntax=docker/dockerfile:1

# --- Build the React UI ---------------------------------------------------------------
FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- Python runtime -------------------------------------------------------------------
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOST=0.0.0.0 \
    PORT=8765 \
    DATA_DIR=/data \
    STATIC_DIR=/app/frontend/dist

# uv provides `uvx`, used to launch the Google Workspace MCP server in stdio mode.
RUN pip install uv

WORKDIR /app/backend
COPY backend/pyproject.toml backend/README.md ./
COPY backend/src ./src
RUN pip install .

COPY --from=frontend /app/frontend/dist /app/frontend/dist

RUN useradd --create-home atrium && mkdir -p /data && chown atrium /data
USER atrium
VOLUME ["/data"]
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health')"

CMD ["atrium"]
