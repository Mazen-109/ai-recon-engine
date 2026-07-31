# T011 — developer entry points. See specs/001-project-foundation/quickstart.md.
.PHONY: help up down migrate dev dev-frontend test test-backend test-frontend \
        test-security lint typecheck coverage clean

help:
	@echo "up             Start PostgreSQL, Redis, Mailpit"
	@echo "down           Stop infrastructure"
	@echo "migrate        Apply database migrations (never runs automatically at boot)"
	@echo "dev            Run the API on :8000"
	@echo "dev-frontend   Run the UI on :5173"
	@echo "test           Run all backend and frontend suites"
	@echo "test-security  Run the cross-tenant and privilege-boundary suites only"
	@echo "lint           Ruff + ESLint"
	@echo "typecheck      mypy (strict) + tsc"
	@echo "coverage       Backend coverage with the 80% gate"

up:
	docker compose up -d
	@echo "Postgres :5432  Redis :6379  Mail inbox http://localhost:8025"

down:
	docker compose down

# Deliberately a separate step from `dev`: migrations must never run at startup.
# Concurrent replicas would race against one database (research.md R9).
migrate:
	cd backend && uv run alembic upgrade head

dev:
	cd backend && uv run uvicorn src.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm run dev

test: test-backend test-frontend

test-backend:
	cd backend && uv run pytest

test-frontend:
	cd frontend && npm run test -- --run

test-security:
	cd backend && uv run pytest tests/security -v

lint:
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd frontend && npm run lint

typecheck:
	cd backend && uv run mypy src
	cd frontend && npm run typecheck

coverage:
	cd backend && uv run pytest --cov=src --cov-report=term-missing --cov-fail-under=80

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type d -name .pytest_cache -prune -exec rm -rf {} +
