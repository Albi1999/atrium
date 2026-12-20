# Atrium developer commands. Run `make help` for the list.
PYTHON ?= python3
VENV := backend/.venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

.DEFAULT_GOAL := help
.PHONY: help install env dev backend frontend build start demo test test-backend test-frontend e2e coverage eval lint format clean

help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z_-]+:.*##/ {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## Install backend (venv) and frontend dependencies
	$(PYTHON) -m venv $(VENV)
	$(PIP) install --upgrade pip
	$(PIP) install -e "backend[dev]"
	cd frontend && npm ci

env: ## Create .env from the template
	@test -f .env && echo ".env already exists" || (cp .env.example .env && echo "Created .env, now add your API key")

backend: ## Run the API with auto-reload on http://127.0.0.1:8765
	cd backend && .venv/bin/uvicorn --factory atrium.api.app:create_app --reload --port 8765

frontend: ## Run the UI dev server on http://localhost:5173
	cd frontend && npm run dev

dev: ## Run backend and frontend together
	@$(MAKE) -j2 backend frontend

build: ## Build the UI so the backend serves everything on one port
	cd frontend && npm run build

start: build ## Build the UI and start Atrium on http://127.0.0.1:8765
	$(VENV)/bin/atrium

demo: build ## Start Atrium fully offline with fake Google data (no keys needed)
	cd backend && .venv/bin/python -m testkit.demo_server --port 8765 --fresh --data-dir /tmp/atrium-demo

test: test-backend test-frontend e2e ## Run every test suite

test-backend: ## Backend unit + integration tests
	cd backend && .venv/bin/pytest

test-frontend: ## Frontend unit and component tests
	cd frontend && npm test

e2e: ## Browser end-to-end tests (Playwright)
	cd frontend && npx playwright test

coverage: ## Coverage reports for backend and frontend
	cd backend && .venv/bin/pytest --cov --cov-report=term --cov-report=xml
	cd frontend && npm run test:coverage

eval: ## Compare providers, e.g. make eval MODELS="gemini/gemini-flash-latest ollama_chat/qwen3:8b"
	cd backend && .venv/bin/python -m evals --models $(or $(MODELS),testkit/scripted-brain) $(EVAL_ARGS)

lint: ## Static checks
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .
	cd frontend && npm run lint

format: ## Auto-format the backend
	cd backend && .venv/bin/ruff format . && .venv/bin/ruff check --fix .

clean: ## Remove build and test artifacts (keeps your data)
	rm -rf frontend/dist frontend/test-results frontend/playwright-report frontend/coverage backend/.pytest_cache backend/.ruff_cache backend/htmlcov backend/coverage.xml
