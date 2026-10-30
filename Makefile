# AgentOS — convenience targets
#
# Local cluster: kind `agentos` (namespaces `agentos` + `agentos-infra`), reached
# on https://agentos.test:8443. AgentOps v2 is a SEPARATE cluster (`ho-agentops`,
# host ports 80/443) and nothing here touches it.

PY ?= python3
PIP ?= pip

.PHONY: help infra-up infra-down api-up worker-up ui-install ui-up bff-up sample-data demo \
        test test-services test-pg test-eks e2e-local e2e-local-quick e2e-device-recon e2e-intent-chat e2e-sso e2e-kb-admin e2e-kb-uat \
        e2e-mcp-admin e2e-mcp-onboarding \
        ci contracts-gen contracts-check \
        bootstrap deploy deploy-api \
        cluster-status assert-real-llm teardown

help:
	@echo "Targets:"
	@echo "  bootstrap     Create the kind cluster 'agentos' + all infra + all apps (idempotent)"
	@echo "  deploy        Rebuild + roll every app on the agentos cluster (scripts/deploy-fast.sh)"
	@echo "  deploy-api    Same, api only"
	@echo "  cluster-status Pods in the agentos + agentos-infra namespaces"
	@echo "  assert-real-llm Fail if the api/worker pods point at llm-sim (run before any golden)"
	@echo "  teardown      Delete the kind cluster 'agentos' (v2 is untouched)"
	@echo "  infra-up      Start Postgres, Keycloak, Temporal, MinIO, OTel via docker compose (no k8s)"
	@echo "  infra-down    Stop the above"
	@echo "  api-up        Start FastAPI service on :8080"
	@echo "  worker-up     Start Temporal worker (requires temporal SDK)"
	@echo "  ui-install    Install Portal (services/ui-v2) deps"
	@echo "  ui-up         Start Vite dev server on :5173 (services/ui-v2)"
	@echo "  bff-up        Start the BFF in watch mode on :8081 (services/bff)"
	@echo "  sample-data   Generate sample CQT + BI fixtures under sample_data/"
	@echo "  demo          Run end-to-end demo (covers all 6 acceptance criteria)"
	@echo "  test          Run all pytest suites"
	@echo "  test-services Run only services/tests"
	@echo "  test-eks      Backend pytest as a Job on dev EKS (ARGS='-k kb -n 4'; G13)"
	@echo "  e2e-local     ONE command: every local E2E lane on the kind cluster agentos"
	@echo "  e2e-local-quick  Same, minus the long real-model Playwright lanes"
	@echo "  e2e-sso       Company SSO via the BFF against the simulated IdP (idp-sim)"
	@echo "  e2e-kb-admin  KbAdmin 11 tabs + KB quality wave 2 (Playwright kb-admin, REAL MODEL)"
	@echo "  e2e-kb-uat    KB UAT pack, automatable rows (Playwright kb-uat, REAL MODEL)"
	@echo "  contracts-gen   Regenerate TS/Python/Rust clients from contracts/"
	@echo "  contracts-check Regenerate, then fail if contracts/generated drifted"

# ── Local kind cluster (prod-like; this is what E2E must run against) ────────
bootstrap:
	bash infra/helm/bootstrap/install-all.sh

deploy:
	./scripts/deploy-fast.sh

deploy-api:
	./scripts/deploy-fast.sh api

cluster-status:
	kubectl --context kind-agentos get pods -n agentos
	kubectl --context kind-agentos get pods -n agentos-infra

# TD-0457 / rules §7.1: a golden or real-model lane is only a gate on a real model.
# Reads the LIVE pod env; exits non-zero when any LLM_BASE_URL_* is the simulator.
assert-real-llm:
	bash scripts/assert-real-llm.sh

teardown:
	bash infra/helm/bootstrap/teardown.sh

# ── Lighter loop: docker-compose infra, no k8s. NOT valid for E2E (bypasses
#    ingress, auth, Temporal and MinIO — a pass here proves nothing about the
#    deployed system).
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

bff-up:
	cd services/bff && npm run dev

sample-data:
	$(PY) scripts/generate_sample_data.py

demo:
	$(PY) scripts/demo_e2e.py

test:
	pytest services -x -ra

test-services:
	pytest services -x -ra

# ── One-command local E2E on the kind cluster `agentos` (rules.md §5.8) ─────
# Runs every lane through the REAL ingress (https://agentos.test:8443), heals
# the known kindnet 504 stall (TD-0575) instead of reporting it as a product
# failure, logs each lane under tmp/e2e-local/<ts>/ and prints one summary
# table. Exits non-zero if any lane fails.
#   e2e-local        golden2 · teach_byot · device1 · device2 · device_recon · parity · sso · teach · kb · kb_admin · kb_uat · kb_lifecycle · intent_chat
#                    · mcp_admin · mcp_onboarding
#   e2e-local-quick  the same minus `teach` + `kb` + `kb_admin` + `kb_uat` + `kb_lifecycle` + `intent_chat` (the long lanes)
#                    · teach_recorded · teach_recorded_generic
# Pick lanes by hand: bash scripts/e2e-local.sh --only golden2,parity | --list
# or through make — everything after `--` goes to the script:
#   make e2e-local -- --only teach_recorded
E2E_LOCAL_ARGS :=
ifneq ($(filter e2e-local e2e-local-quick,$(firstword $(MAKECMDGOALS))),)
E2E_LOCAL_ARGS := $(wordlist 2,$(words $(MAKECMDGOALS)),$(MAKECMDGOALS))
ifneq ($(E2E_LOCAL_ARGS),)
# The extra words are script arguments, not targets: give each a no-op rule.
$(eval $(E2E_LOCAL_ARGS):;@:)
endif
endif

e2e-local:
	bash scripts/e2e-local.sh $(E2E_LOCAL_ARGS)

e2e-local-quick:
	bash scripts/e2e-local.sh --quick $(E2E_LOCAL_ARGS)

# Single lanes (spec tax-reconciliation-onboarding T-5): machine downloads → union →
# reconcile with a simulated device; the intent golden through both chat doors.
e2e-device-recon:
	bash scripts/e2e-local.sh --only device_recon

e2e-intent-chat:
	bash scripts/e2e-local.sh --only intent_chat

# Company SSO through the BFF against the simulated IdP `idp-sim` on the LOCAL
# Keycloak (spec v3-sso-login T-7; infra/keycloak/provision-idp-sim.py).
e2e-sso:
	bash scripts/e2e-local.sh --only sso

# KbAdmin 11 tabs + KB quality wave 2 ported from v2 (spec kb-v2-port T-17 / T-21).
# Needs realm users hr.operator / hr.lead / hr.approver (infra/keycloak/seed-local-users.py).
e2e-kb-admin:
	bash scripts/e2e-local.sh --only kb_admin

# KB UAT pack, automatable rows (spec kb-faq-admin-restore T-13; docs/guides/kb-uat-pack.html):
# menu position, upload, a document's FAQs, 3-step chain by the 3 HR roles, unpublish, QMS link,
# OCR review. Same realm users as e2e-kb-admin.
e2e-kb-uat:
	bash scripts/e2e-local.sh --only kb_uat

# Spec mcp-enablement: the R-12 admin screen (Playwright) and T-8 "Onboarding nhân sự mới"
# taught by chat, run on the MCP mocks through the gateway, graded against a golden.
e2e-mcp-admin:
	bash scripts/e2e-local.sh --only mcp_admin

e2e-mcp-onboarding:
	bash scripts/e2e-local.sh --only mcp_onboarding

# Real-PostgreSQL lane (the PG-only harness: there is no SQLite path).
# AGENTOPS_TEST_PG_URL keeps its v2 name on purpose — ADR-0069 §6 carve-out #2
# (it is the test harness's variable, not runtime app config). Point it at the
# agentos cluster's Postgres:
#   kubectl --context kind-agentos port-forward -n agentos-infra pod/postgres-postgresql-0 5433:5432 &
#   AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5433/agentos make test-pg
# Backend pytest INSIDE the dev EKS cluster (spec dev-env-eks T-10, rule G13): in-cluster
# image build + an ephemeral PG sidecar per run; results under tmp/test-eks/<run>/.
#   make test-eks ARGS='services/tests -k "kb or auth" -n 4'
test-eks:
	bash scripts/test-eks.sh $(ARGS)

test-pg:
	@test -n "$(AGENTOPS_TEST_PG_URL)" || { echo "ERROR: set AGENTOPS_TEST_PG_URL=postgresql://… (see the comment above this target)"; exit 1; }
	pytest -p no:cacheprovider -o addopts='' services/tests/test_fresh_db_migrate_pg.py -v -ra

# Contract-first codegen (R-38 / ADR-0067). contracts/ is the source of truth for
# the HTTP API and the device/BFF frames; the TypeScript, Python and Rust clients
# under contracts/generated/ are machine-written from it and committed, so a
# shape change shows up in review.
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
