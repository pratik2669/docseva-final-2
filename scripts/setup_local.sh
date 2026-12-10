#!/usr/bin/env bash
# One-command local setup for SafeTag.
set -euo pipefail

cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.local.example .env
  echo "Created .env from .env.local.example"
fi

python3 scripts/ensure_secret_key.py .env

python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

python manage.py migrate
python manage.py check

echo
echo "Ready. Start the server with:"
echo "  source .venv/bin/activate && python manage.py runserver"
echo "Then open http://127.0.0.1:8000/"
