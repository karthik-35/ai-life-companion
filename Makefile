SHELL := /bin/sh
PYTHON ?= python3
VENV := .venv
PY := $(CURDIR)/$(VENV)/bin/python
PIP := $(PY) -m pip
ALEMBIC := $(CURDIR)/$(VENV)/bin/alembic
RUFF := $(CURDIR)/$(VENV)/bin/ruff
COMPOSE := docker compose
export PIP_CACHE_DIR := $(CURDIR)/.cache/pip
export UV_CACHE_DIR := $(CURDIR)/.cache/uv

.PHONY: help env install up down logs ps db migrate migration downgrade dev-backend dev-frontend lint format typecheck test test-unit test-backend test-frontend test-frontend-api test-integration test-db test-docker test-docker-down build check smoke
.PHONY: lock-backend lock-frontend install-backend install-frontend test-tooling test-vite-proxy test-recovery verify git-status github-setup
.PHONY: smoke-auth auth-prune test-chat install-chat-browser

help:
	@echo "ALC Milestone 1C"
	@echo "  make env             Create .env without overwriting existing configuration"
	@echo "  make up              Build and start PostgreSQL, migrations, API, and UI"
	@echo "  make down            Stop services; preserve database data"
	@echo "  make install         Install local Python and frontend dependencies"
	@echo "  make lock-backend    Resolve portable runtime and development Python locks (requires uv)"
	@echo "  make lock-frontend   Generate/update npm lockfile; installation then uses npm ci"
	@echo "  make db migrate      Start database and apply migrations"
	@echo "  make dev-backend     Start reloadable API (run in its own terminal)"
	@echo "  make dev-frontend    Start Vite (run in its own terminal)"
	@echo "  make check           Lint, typecheck, unit tests, and frontend build"
	@echo "  make test-frontend-api Run API-client tests without npm dependencies"
	@echo "  make test-integration Run PostgreSQL tests against the disposable test DB"
	@echo "  make test-docker     Run all backend/frontend tests inside Docker"
	@echo "  make smoke           Check the running stack over HTTP"
	@echo "  make smoke-auth      Check cookies, CSRF, and protected routes over HTTP"
	@echo "  make auth-prune      Remove expired authentication metadata (preserves user data)"
	@echo "  make test-vite-proxy Check Vite's development proxy against the running API"
	@echo "  make test-recovery   Stop/restart local DB and verify API failure/recovery"
	@echo "  make install-chat-browser Install Chromium for deterministic browser acceptance"
	@echo "  make test-chat       Run desktop/mobile chat acceptance in an isolated schema"
	@echo "  make verify          Run foundation, authentication, and chat gates; stop on any failure"
	@echo "  make github-setup    Configure private GitHub repo after verified CLI authentication"

env:
	@test -f .env || cp .env.example .env

$(VENV)/bin/python:
	$(PYTHON) -m venv $(VENV)

lock-backend:
	$(PYTHON) scripts/lock_backend.py

lock-frontend:
	cd frontend && npm install --package-lock-only --ignore-scripts

install: env install-backend install-frontend

install-backend: $(VENV)/bin/python
	@test -f backend/requirements-dev.lock || (echo 'Missing Python development lock; run make lock-backend'; exit 1)
	$(PIP) install -r backend/requirements-dev.lock
	$(PIP) install --no-deps -e ./backend

install-frontend:
	@test -f frontend/package-lock.json || (echo 'Missing npm lock; run make lock-frontend'; exit 1)
	cd frontend && npm ci

up: env
	$(COMPOSE) up --build -d --wait

down:
	$(COMPOSE) down --remove-orphans

logs:
	$(COMPOSE) logs -f --tail=100

ps:
	$(COMPOSE) ps -a

db: env
	$(COMPOSE) up -d --wait db

migrate:
	cd backend && $(ALEMBIC) upgrade head

migration:
	@test -n "$(message)" || (echo 'Usage: make migration message="description"'; exit 1)
	cd backend && $(ALEMBIC) revision --autogenerate -m "$(message)"

downgrade:
	cd backend && $(ALEMBIC) downgrade -1

dev-backend:
	cd backend && $(PY) -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-proxy-headers

dev-frontend:
	cd frontend && npm run dev -- --host 127.0.0.1

lint:
	$(RUFF) check backend scripts
	$(RUFF) format --check backend scripts
	cd frontend && npm run lint

format:
	$(RUFF) check --fix backend scripts
	$(RUFF) format backend scripts

typecheck:
	cd frontend && npm run typecheck

test: test-unit

test-unit: test-backend test-frontend test-tooling

test-tooling:
	$(PY) -m pytest scripts/tests -v

test-backend:
	cd backend && $(PY) -m pytest -m 'not integration' -v

test-frontend:
	cd frontend && npm test

test-frontend-api:
	cd frontend && npm run test:api

test-db:
	$(COMPOSE) --profile test up -d --wait test-db

test-integration: test-db
	$(PY) scripts/run_integration_tests.py $(COMPOSE)

test-docker:
	$(COMPOSE) --profile test build backend-test frontend-test
	$(COMPOSE) --profile test up -d --wait test-db
	$(COMPOSE) --profile test run --rm backend-test
	$(COMPOSE) --profile test run --rm frontend-test

test-docker-down:
	$(COMPOSE) --profile test stop test-db
	$(COMPOSE) --profile test rm -f test-db

build:
	cd frontend && npm run build

check: lint typecheck test-unit build

smoke:
	$(PYTHON) scripts/smoke.py

smoke-auth:
	$(PYTHON) scripts/smoke_auth.py

auth-prune:
	cd backend && $(PY) -m app.maintenance

install-chat-browser:
	cd frontend && npx playwright install chromium

test-chat: test-db
	$(PY) scripts/check_chat.py

test-vite-proxy:
	$(PYTHON) scripts/check_vite_proxy.py

test-recovery:
	$(PYTHON) scripts/check_db_recovery.py

# Deliberately sequential: an unmet prerequisite must stop milestone acceptance.
verify:
	$(MAKE) check
	$(MAKE) db
	$(MAKE) migrate
	$(MAKE) test-integration
	$(MAKE) test-docker
	$(MAKE) up
	$(MAKE) smoke
	$(MAKE) smoke-auth
	$(MAKE) test-vite-proxy
	$(MAKE) test-recovery
	$(MAKE) test-chat

git-status:
	git status --short --branch
	git log -1 --oneline
	git remote -v

github-setup:
	$(PYTHON) scripts/setup_github.py
