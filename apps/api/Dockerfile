FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_SYSTEM_PYTHON=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends espeak-ng curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.5.14 /uv /usr/local/bin/uv

WORKDIR /app

COPY packages/mcp-docs ./packages/mcp-docs
COPY apps/api/pyproject.toml apps/api/uv.lock apps/api/alembic.ini ./apps/api/
COPY apps/api/alembic ./apps/api/alembic
COPY apps/api/app ./apps/api/app

WORKDIR /app/apps/api
RUN uv pip install --no-cache -e .

EXPOSE 8000

# Single worker keeps in-memory SessionBusManager & TTS cache consistent for MVP launch.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
