#!/usr/bin/env sh
# SafeTag entrypoint: wait for the database, migrate, collect static, serve.
set -e

echo "[entrypoint] Starting SafeTag..."

python - <<'PY'
import os, sys, time
import dj_database_url, psycopg

url = os.environ.get("DATABASE_URL", "")
if not url:
    print("[entrypoint] No DATABASE_URL — skipping database wait.")
    sys.exit(0)

cfg = dj_database_url.parse(url)
for attempt in range(30):
    try:
        conn = psycopg.connect(
            host=cfg.get("HOST", "localhost"),
            port=cfg.get("PORT", 5432),
            dbname=cfg.get("NAME", "postgres"),
            user=cfg.get("USER", "postgres"),
            password=cfg.get("PASSWORD", ""),
            connect_timeout=2,
        )
        conn.close()
        print(f"[entrypoint] Database ready after {attempt + 1} attempt(s).")
        sys.exit(0)
    except Exception as exc:
        print(f"[entrypoint] DB not ready ({attempt + 1}/30): {exc}")
        time.sleep(2)

print("[entrypoint] ERROR: database not ready after 60s. Aborting.")
sys.exit(1)
PY

echo "[entrypoint] Applying migrations..."
python manage.py migrate --noinput

if [ "${SKIP_COLLECTSTATIC:-False}" != "True" ]; then
    echo "[entrypoint] Collecting static files..."
    python manage.py collectstatic --noinput --clear
fi

echo "[entrypoint] Ready. Handing off to: $*"
exec "$@"
