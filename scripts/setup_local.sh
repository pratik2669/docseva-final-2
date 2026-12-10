#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.local.example .env
  echo "Created .env from .env.local.example"
fi

# No default secret ships in the repo — generate a unique SECRET_KEY on first run.
python scripts/ensure_secret_key.py .env

python -m venv .venv
# shellcheck source=/dev/null
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py create_default_plans
python manage.py check

echo "Local setup complete. Run: source .venv/bin/activate && python manage.py runserver"
