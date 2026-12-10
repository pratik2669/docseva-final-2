.PHONY: help install run migrate test lint check docker-up docker-down

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

install: ## Install dependencies and prepare .env
	python -m venv .venv
	.venv/bin/pip install -r requirements.txt
	cp -n .env.local.example .env || true
	.venv/bin/python scripts/ensure_secret_key.py .env

run: ## Start the dev server
	.venv/bin/python manage.py runserver

migrate: ## Apply migrations
	.venv/bin/python manage.py migrate

test: ## Run the test suite
	.venv/bin/python manage.py test emergency

lint: ## Lint and format check
	.venv/bin/ruff check .
	.venv/bin/black --check .

check: ## Django deployment check
	.venv/bin/python manage.py check --deploy

docker-up: ## Start with docker compose
	docker compose up --build

docker-down: ## Stop the stack
	docker compose down
