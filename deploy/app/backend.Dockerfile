FROM ghcr.io/astral-sh/uv:0.13.8 AS uv
FROM python:3.12-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_LINK_MODE=copy PATH="/app/backend/.venv/bin:$PATH"
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini ./
COPY backend/scripts/setup_agent_checkpoints.py ./scripts/setup_agent_checkpoints.py
COPY backend/scripts/rebuild_vectors.py backend/scripts/report_operations.py backend/scripts/report_retention.py backend/scripts/monitor_operations.py ./scripts/
COPY backend/scripts/bootstrap_platform_admin.py ./scripts/bootstrap_platform_admin.py
RUN useradd --uid 10001 --create-home app && mkdir -p /data/storage /data/beat && chown -R app:app /data
USER 10001:10001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
