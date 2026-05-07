# CoherentConnect Backend — FastAPI + Playwright + Chromium
# Build context: repo root (because requirements.txt lives at root)
# Build from repo root:
#   docker build -f backend/Dockerfile -t cc-backend .

FROM mcr.microsoft.com/playwright/python:v1.55.0-jammy

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000

WORKDIR /app

# Python deps (cached layer — only rebuilt when requirements.txt changes)
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Application code
COPY backend/ ./backend/

# Playwright base image ships with `pwuser` (UID 1000). Reuse it instead of creating a new user.
RUN chown -R pwuser:pwuser /app
USER pwuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request,sys; \
    urllib.request.urlopen('http://localhost:${PORT:-8000}/health', timeout=3); sys.exit(0)" || exit 1

# Bind 0.0.0.0 so Caddy in the compose network can reach us
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
