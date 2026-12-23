# AgentOS — AI Software Company OS (orca core + donor skeleton + orca-bridge)
#
# Dev chạy THUẦN MÁY MAC, không docker/k8s: PG native qua Homebrew
# (postgresql@16 + pgvector, `brew services start postgresql@16`, DB `agentos_dev`).
# EKS tooling để dành, không dùng trong loop hằng ngày.

PY ?= .venv/bin/python
PIP ?= .venv/bin/pip
TEST_PG_URL ?= postgresql://localhost:5432/agentos_dev

.PHONY: help test test-eks contracts-gen contracts-check ci api ui-install ui-up venv smoke

help:
	@echo "Targets:"
	@echo "  venv            Create .venv + install services/requirements.txt"
	@echo "  test            Backend pytest on local PG (TEST_PG_URL, default agentos_dev)"
	@echo "  test-eks        Backend pytest as a Job on dev EKS (dormant)"
	@echo "  api             Run the minimal FastAPI on :8080"
	@echo "  smoke           Boot api + curl healthz/rpc/login, exit non-zero khi hỏng"
	@echo "  contracts-gen   Regenerate TS/Python/Rust clients from contracts/"
	@echo "  contracts-check Regenerate, then fail if contracts/generated drifted"
	@echo "  ci              Install deps + run the tooling tests (mirror of CI)"
	@echo "  ui-install      Install Portal (services/ui-v2) deps"
	@echo "  ui-up           Start Vite dev server (services/ui-v2)"

venv:
	python3.12 -m venv .venv && $(PIP) install -r services/requirements.txt

# PG-only harness: AGENTOPS_TEST_PG_URL (legacy env name, sanctioned carve-out) is
# required; PG-backed tests skip without it.
test:
	AGENTOPS_TEST_PG_URL=$(TEST_PG_URL) $(PY) -m pytest services/tests $(ARGS) -o addopts=""

# Dormant: kept for when a shared deploy target returns (spec orca-bridge R-6).
test-eks:
	bash scripts/test-eks.sh $(ARGS)

# Contract-first codegen (R-38 / ADR-0067). contracts/ is the source of truth;
# clients under contracts/generated/ are machine-written and committed.
contracts-gen:
	bash scripts/contracts/gen.sh

contracts-check:
	bash scripts/contracts/check.sh

ui-install:
	cd services/ui-v2 && npm install

ui-up:
	cd services/ui-v2 && npm run dev

api:
	$(PY) -m services.api

smoke:
	bash scripts/smoke.sh

# Mirror of .gitlab-ci.yml test jobs — keep in sync.
ci:
	$(PY) -m pip install --upgrade pip
	$(PIP) install -r services/requirements.txt pytest
	$(PY) -m pytest scripts/ci/tests -q -o addopts=""
