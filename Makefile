# HO AgentOps — convenience targets

PY ?= python3
PIP ?= pip

.PHONY: help infra-up infra-down api-up worker-up ui-install ui-up sample-data demo test test-services test-pg ci contracts-gen contracts-check

help:
	@echo "Targets:"
	@echo "  infra-up      Start Postgres, Keycloak, Temporal, MinIO, OTel via docker compose"
	@echo "  infra-down    Stop the above"
	@echo "  api-up        Start FastAPI service on :8080"
	@echo "  worker-up     Start Temporal worker (requires temporal SDK)"
	@echo "  ui-install    Install Portal (services/ui-v2) deps"
	@echo "  ui-up         Start Vite dev server on :5173 (services/ui-v2)"
	@echo "  sample-data   Generate sample CQT + BI fixtures under sample_data/"
	@echo "  demo          Run end-to-end demo (covers all 6 acceptance criteria)"
	@echo "  test          Run all pytest suites"
	@echo "  test-services Run only services/tests"
	@echo "  contracts-gen   Regenerate TS/Python/Rust clients from contracts/"
	@echo "  contracts-check Regenerate, then fail if contracts/generated drifted"

infra-up:
	docker compose -f infra/docker-compose.dev.yml up -d

infra-down:
	docker compose -f infra/docker-compose.dev.yml down

api-up:
	$(PY) -m services.api

worker-up:
	$(PY) -m services.runtime.worker

ui-install:
	cd services/ui-v2 && npm install

ui-up:
	cd services/ui-v2 && npm run dev

sample-data:
	$(PY) scripts/generate_sample_data.py

demo:
	$(PY) scripts/demo_e2e.py

test:
	pytest services -x -ra

test-services:
	pytest services -x -ra

# Real-PostgreSQL lane (keystone of the PG-only harness migration). Set
# AGENTOPS_TEST_PG_URL to a postgresql:// DSN — e.g. port-forward the kind PG:
#   kubectl port-forward -n ho-agentops-infra pod/postgres-postgresql-0 5433:5432 &
#   AGENTOPS_TEST_PG_URL=postgresql://<user>:<pass>@127.0.0.1:5433/agentops make test-pg
test-pg:
	@test -n "$(AGENTOPS_TEST_PG_URL)" || { echo "ERROR: set AGENTOPS_TEST_PG_URL=postgresql://… (see docs/plans/test-harness-pg-only-2026-06-17.html)"; exit 1; }
	pytest -p no:cacheprovider -o addopts='' services/tests/test_fresh_db_migrate_pg.py -v -ra

# Contract-first codegen (T-34 / R-38 / ADR-0067). contracts/ is the source of
# truth for the HTTP API and the device/BFF frames; the TypeScript, Python and
# Rust clients under contracts/generated/ are machine-written from it and
# committed, so a shape change shows up in review.
#   contracts-gen    regenerate all three languages
#   contracts-check  regenerate, then fail if the tree moved (CI + pre-commit)
# One-time toolchain install (pinned versions): bash scripts/contracts/install.sh
contracts-gen:
	bash scripts/contracts/gen.sh

contracts-check:
	bash scripts/contracts/check.sh

# Mirror of .github/workflows/ci.yml — keep these two in sync.
ci:
	$(PY) -m pip install --upgrade pip
	$(PIP) install -r services/requirements.txt
	$(PIP) install pytest pytest-asyncio
	pytest -ra
	npm --prefix services/ui-v2 install
	npm --prefix services/ui-v2 run build
