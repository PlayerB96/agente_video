.PHONY: setup-back setup-front dev-back dev-front build-front serve migrate test lint typecheck check

VENV := .venv/bin
PYTHON := $(VENV)/python

setup-back:
	python3 -m venv .venv
	$(VENV)/pip install --upgrade pip
	$(VENV)/pip install -e ".[dev]"

setup-front:
	pnpm --dir frontend install

migrate:
	$(VENV)/alembic upgrade head

dev-back:
	$(VENV)/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

dev-front:
	pnpm --dir frontend dev

build-front:
	pnpm --dir frontend build

serve: build-front
	$(VENV)/uvicorn app.main:app --host 0.0.0.0 --port 8000

test:
	$(VENV)/pytest

lint:
	$(VENV)/ruff check app tests

typecheck:
	$(VENV)/mypy app
	pnpm --dir frontend type-check

check: lint typecheck test build-front
