@.kiro/steering/rules.md

# CLAUDE.md — frt-aix-bo (HO AgentOps Platform)

> **All working rules live in `.kiro/steering/rules.md`** (imported on line 1 — §0 Harness
> north-star · §1–2 lifecycle/DAG · §3 architecture · §4 LLM · §5 infra/deploy · §6 code
> health · §7 eval · §8 review · §9 security · §10 techdebt · §11 BMAD · §12 verify-before-claim).
> This file is **repo map + key commands only** — do not duplicate rules here. Keep it current on
> big moves; trust the code over this list.

## What this is

Multi-tenant **AgentOps platform** for FPT Retail finance/back-office ops (tenants: FPTShop,
Long Châu). Users compose **agents** (instances of platform-defined **agent types**) into
**flows** (DAGs) that run on **Temporal** workers. Domains: e-invoice/tax reconciliation, BI
reporting, anomaly detection, approvals, notifications, KB policy chatbot. Primary UI language
is Vietnamese (`vi`); EN overlaid. Compliance-heavy (CASAN / ISO 42001 / EU AI Act / NIST).

## Branch & commit (operational — read first)

- **`ci` is the integration branch** ("our main"); it is what deploys. **Local `ci` is
  PULL-ONLY** — never commit to / push / modify `ci`. Branch `feat/*` / `fix/*` off `ci`, open an
  MR into `ci`. `origin` is the only remote (`git fetch origin ci`). CI is **opt-in**
  (`RUN_CI=true`, never auto-created). (rules.md §5.13 / §11.)
- **Commit ONLY after the user has tested and confirmed success** — never on your own judgement.
  One scoped unit per commit; conventional-commit message (`feat(scope): …` / `fix(scope): …`),
  3–5 lines, the crucial technical detail without padding. **Author = the committing developer's
  own git identity; NEVER add `Co-Authored-By` / any AI-attribution line.** Security-scan the diff
  before every commit/push (rules.md §9).

## Architecture (request → execution)

```
React UI (services/ui-v2 — Portal, Vite + React + TS)
   │  REST + SSE
FastAPI app (services/api)            ── auth (Keycloak), RBAC (domain×archetype),
   │  enqueue                            intake/builder, teams, admin, marketplace, KB
Temporal worker (services/runtime)    ── workflow.py orchestrates a flow DAG; each
   │                                     agent type → an activity; ai/ = LLM agents + guard
Postgres (psycopg3, pgvector) + Redis + MinIO/S3 (boto3)
   │
OpenTelemetry / Prometheus (/metrics) ── observability + ai_invocations audit
Self-hosted LLM via openai_compat     ── ollama (local) / vLLM in-cluster on company GPU,
  (services/runtime/ai, ADR-0057)        per-tier config; Anthropic ONLY when a tier is
                                         explicitly set to it. Topic guard: ai/guard/.
```

## Skill-type system (core domain concept)

- **Registry:** `services/runtime/skill_types/__init__.py` — `register_skill_type()` defines every
  built-in type (**17 today**: `form_upload, fetch, detect, mapping, narrative, extractor,
  reconcile, approval, transform, report, action, notify, sentinel, evaluator, db_insert,
  dataset_source, dataset_sink`; `extractor` registers in `skill_types/__init__.py`,
  `dataset_*` in `skill_types/dataset_{source,sink}_skill_type.py` via `activities/__init__.py`;
  the count is asserted in `services/tests/test_skill_types_registry.py`). Each declares
  `delegation_level` (CASAN L0–L5, enum `DelegationLevel` in the same module), `execution_mode`
  (deterministic/llm/conditional, REQUIRED), `category` (REQUIRED), `config_schema`,
  `default_tools`. *(Formerly `agent_types/` + "archetype" — renamed; glossary:
  `docs/conventions/digital-workforce-glossary.md`.)*
- **Skill types are platform CODE; skill/worker instances are user CONFIG.** Adding a type is a
  code MR; facets are fail-closed (missing → ValueError at import).
- **Family taxonomy** is a *separate* module: `services/runtime/workers/__init__.py`
  (`SkillFamily` = 4 families human/ai/system/governance; `_SKILL_TYPE_TO_FAMILY` maps 13 skill
  types — `extractor`, `db_insert`, `dataset_*` have no family yet) — see rules.md §3.

## Repository map (key areas — not exhaustive)

| Path | Purpose |
|------|---------|
| `services/api/` | FastAPI app. `app.py` (entry), `auth.py`/`permissions.py`/`authz_evaluator.py` (Keycloak + RBAC), `routes_*.py` (intake, builder, agents, teams, admin, marketplace, KB…), `config*.py` incl. `config_llm.py` (LLM tiers, ADR-0057), `repos/`, `middleware/`. |
| `services/runtime/` | Temporal worker + domain logic. `worker.py`, `workflow.py` (flow DAG), `executor.py`, `store.py`, `migrate.py` + `migrations*/`, `dag_scheduler.py`. Subpkgs: `skill_types/`, `workers/`, `ai/` (LLM agents: team_compose/_skill_factory/intake_*, eval/, **guard/** topic-safety, kb_* persona/verify), `tools/`, `activities/`, compliance packs (`governance/`, `eu_ai_act/`, `knowledge/`, `memory/`…). |
| `services/ui-v2/` | **Portal — the ONLY frontend tree.** Independent Vite/React/TS app (own `package.json`, `e2e/`, `playwright.config.ts`); Tailwind v4 `@theme` tokens, react-router-dom, TanStack Query; KB golden E2E lane (`npm run e2e:kb`). The FE rules in rules.md §3.7 target this tree. *(The legacy v2 `services/ui` app was deleted 2026-10-15 — TD-0407; it still lives in the `frt-aix-bo` repo.)* |
| `services/notifications/` | Email/notification send (MS Graph), recipients/guardrails/templates — drives `notify`. |
| `services/{integrations,marketplace,sdk,domain}/` | Connectors (`fptchat/`), agent/domain-pack marketplace, SDK (`domain_pack/`), domain-pack defs. |
| `services/{iso42001,infra}/`, `services/runtime/{eu_ai_act,governance}/` | Compliance/CASAN + shared infra (`services/infra/metrics.py`). |
| `services/tests/` | pytest suites (**PG-only harness** — see commands). |
| `services/oss-toolkit/` | Standalone OSS tooling (e.g. `casan-assess-cli`). |
| `infra/` | `helm/`, `k8s/`, `kind/` (`host-ollama.yaml`), `docker/`, `temporal/`, `postgres/`, `keycloak/`, `minio/`, `otel-config.yaml`. |
| `scripts/` | `deploy-fast.sh`, `secret-scan.sh` + `install-pre-commit.sh` + `lint-guardrails.sh` (pre-commit gate), `casan-assess.py`, `generate_sample_data.py`. |
| `docs/` | `specs/` (specs referenced from code), `adr/`, `architecture/`, `roadmap/decisions/` (ADRs incl. 0057), `conventions/` (canonical FE/BE rules + `steering-archive/`), `techdebt/TECHDEBT.md`, `guide/` (user guides), `onboarding.html`. |
| `templates/` · `policies/` · `sample_data/` · `deploy/` · `neon-flow-app/` | Flow templates · policy JSON · demo fixtures · deploy manifests · separate FE app. |

## Key commands (verified)

```bash
# Bring up full stack on local kind (idempotent): cluster + infra + app
bash infra/helm/bootstrap/install-all.sh      # app at https://agentops.test (seed user finance.lead / demo)

# Redeploy a code change (fast local-kind path): rebuild image + roll pods
./scripts/deploy-fast.sh api ui-v2 worker     # or `all` (default); `--helm` when chart/values change; FAST_NO_BUILD=1 to just restart

# Lighter loop (no kind — NOT for E2E; bypasses ingress/auth)
make infra-up        # docker-compose infra       make api-up (:8080)    make ui-up (:5173)

# Tests — PG-ONLY harness: AGENTOPS_TEST_PG_URL (a postgresql:// DSN) is REQUIRED or conftest raises.
kubectl port-forward -n ho-agentops-infra pod/postgres-postgresql-0 5433:5432 &
AGENTOPS_TEST_PG_URL=postgresql://<user>:<pass>@127.0.0.1:5433/agentops .venv/bin/python -m pytest services -x -ra
AGENTOPS_TEST_PG_URL=postgresql://…@127.0.0.1:5433/agentops make test-pg   # fresh-DB migrate check
cd services/ui-v2 && npm run test             # FE unit (vitest)
cd services/ui-v2 && npm run e2e:kb           # KB golden E2E (playwright --project=kb)

# Inspect DB with TablePlus against the port-forwarded in-cluster PG (127.0.0.1:5433)
```

## Conventions (repo-specific; full rules in rules.md)

- **Lint:** ruff (`py312`, line-length 100). `.githooks/pre-commit` is the single local gate
  (secret/PII scan ALWAYS; eslint on staged UI; ruff guardrails on staged `.py`) — install once:
  `bash scripts/install-pre-commit.sh` (sets `core.hooksPath=.githooks`). Never `--no-verify`.
- **Tenancy:** multi-tenant Postgres RLS via `SET LOCAL ROLE` (isolate `SET ROLE` in a SAVEPOINT;
  resolve/propagate `tenant_id` fail-closed on the worker path).
- **UI docs:** every change to a `services/ui-v2` component/screen updates the matching section of
  `docs/guide/user-guide.html` (VN) + `agentops-user-guide.html` (EN) in the same change.
- **Canonical convention docs:** `docs/conventions/` (frontend/backend architecture); deviations
  need an ADR (`docs/adr/`).
