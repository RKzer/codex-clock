# Build from the repository root:
#   docker build -f backend/Dockerfile -t codex-clock .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CODEX_CLOCK_DB=/data/codex_clock.sqlite3 \
    CODEX_CLOCK_PWA_DIR=/app/pwa

WORKDIR /app
COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend/app /app/app
COPY pwa /app/pwa
RUN mkdir -p /data

EXPOSE 8000
CMD ["uvicorn", "app.main:create_default_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
