# syntax=docker/dockerfile:1.7
# ANATOVA 2.0 - one image that contains the API and (optionally) the built web app.
#   docker build -t anatova .                                   # same-origin: the API also serves the SPA
#   docker build --build-arg VITE_API_BASE_URL=https://api.anatova.com -t anatova .   # SPA baked for a separate API host
# Runtime configuration comes only from environment variables (see .env.example); nothing secret is baked into the image.

ARG PYTHON_VERSION=3.13
ARG NODE_VERSION=22

# ---------------------------------------------------------------- stage 1: build the web app
FROM node:${NODE_VERSION}-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
# the AI chat is hidden unless this is exactly "true" (frontend/src/features.ts); on Render set it as an environment variable and redeploy
ARG VITE_ENABLE_CHAT=""
ENV VITE_ENABLE_CHAT=${VITE_ENABLE_CHAT}
ARG VITE_LEARNER_LANGUAGES="en,ru,ar"
ENV VITE_LEARNER_LANGUAGES=${VITE_LEARNER_LANGUAGES}
# Public, non-secret build flag. Only set true after the operator approves the legal copy.
ARG VITE_LEGAL_PUBLIC="false"
ENV VITE_LEGAL_PUBLIC=${VITE_LEGAL_PUBLIC}
RUN npm run build

# ---------------------------------------------------------------- stage 2: Python dependencies in an isolated venv
FROM python:${PYTHON_VERSION}-slim-bookworm AS pydeps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /w
COPY backend/requirements.txt ./
RUN python -m venv /opt/venv && /opt/venv/bin/pip install -r requirements.txt

# ---------------------------------------------------------------- stage 3: runtime (no compilers, no build tools, non-root)
FROM python:${PYTHON_VERSION}-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH \
    ENVIRONMENT=production \
    LOG_FORMAT=json \
    STORE_UPLOADED_FILES=false \
    PORT=8080
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=pydeps /opt/venv /opt/venv
COPY backend/app /app/backend/app
COPY backend/alembic /app/backend/alembic
COPY backend/alembic.ini /app/backend/alembic.ini
COPY --from=web /web/dist /app/frontend/dist
USER 10001:10001
WORKDIR /app/backend
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/health/live' % os.environ.get('PORT', '8080'), timeout=3)"
# WEB_CONCURRENCY = uvicorn workers per container (rate-limit buckets are per process; see docs/DEPLOYMENT.md)
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers ${WEB_CONCURRENCY:-1} --no-server-header --no-access-log"]
