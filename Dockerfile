# ─────────────────────────────────────────────────────────────
# SafeTag — production image (multi-stage, non-root)
# ─────────────────────────────────────────────────────────────

FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
COPY requirements/ ./requirements/
RUN pip install --prefix=/install -r requirements.txt

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PORT=8000

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system safetag \
    && useradd --system --gid safetag --home-dir /home/safetag safetag

WORKDIR /app
COPY --from=builder /install /usr/local
COPY --chown=safetag:safetag . .

RUN mkdir -p /app/staticfiles \
    && chown -R safetag:safetag /app/staticfiles \
    && chmod +x ./entrypoint.sh

USER safetag
EXPOSE 8000

ENTRYPOINT ["./entrypoint.sh"]
CMD ["sh", "-c", "gunicorn docseva.wsgi:application \
    --bind 0.0.0.0:$PORT \
    --workers ${GUNICORN_WORKERS:-3} \
    --timeout ${GUNICORN_TIMEOUT:-60} \
    --max-requests ${GUNICORN_MAX_REQUESTS:-1200} \
    --max-requests-jitter ${GUNICORN_MAX_REQUESTS_JITTER:-200} \
    --access-logfile - \
    --error-logfile - \
    --log-level info"]
