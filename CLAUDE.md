# CLAUDE.md — AgentOS (AI Software Company OS)

> **Identity:** core runtime = **orca/Wakii** headless (Unix-socket RPC, team-chat.db, captain +
> workers). Repo = **donor skeleton** (harness blocks reused from old AgentOS) + **orca RPC facade**
> nhúng trong api (1 process duy nhất). Mục tiêu sản phẩm: 1 dự án = 1 team bot, user giao việc lên
> để bot tự làm việc. Spec sống duy nhất: `docs/specs/orca-bridge.html` (template:
> `docs/specs/_template.html`).

⚠️ **AgentOps v2 (`ho-agentops` cluster) is a different product, LIVE on this machine** — never
point tests, port-forwards or kubectl/helm writes at anything named `*agentops*`; always pass an
explicit `--context` (dev EKS = `eks-agentos-dev`, kubeconfig `~/.kube/agentos-eks-dev.yaml`).

## Repo map

| Path | Purpose |
|------|---------|
| `services/api/orca_rpc.py` | HTTP → orca Unix-socket RPC (`POST /rpc/<method>` 1:1 map, NDJSON envelope, per-request `authToken`, callerScope pin) — gộp vào api, 1 process. Spec R-1–R-8. |
| `services/runtime/ai/` | Donor harness: `llm_service`/`gateway` (LLM tiers, config-only routing), `guard/` (input/output guards, policy-as-data, fail-closed), `redactor.py`, `audit.py` + `ai_invocations`, `eval/` (guard_bakeoff + thresholds). |
| `services/api/` | Minimal FastAPI: healthz / health / metrics; auth/RBAC modules kept as donor. |
| `services/runtime/migrations/` | Idempotent PG migrations (`migrate.py` entry). |
| `services/ui-v2/` | Portal skeleton — the only FE tree (Vite/React/TS, Tailwind v4 `@theme`, typed client, TanStack Query). |
| `services/bff/` | Fastify BFF. |
| `contracts/` | OpenAPI + JSON Schema → generated TS/Py/Rust clients (`contracts/generated/`). |
| `infra/` | Helm `agentos-api`, `eks/` manifests, `keycloak/`, `docker/` images. |
| `scripts/` | `secret-scan.sh`, `lint-guardrails.sh`, FE gates, `gitlab/` tracker tooling, `test-eks.sh`, contracts pipeline. |
| `services/tests/` | PG-only pytest harness (local PG via Homebrew; `make test`). |

## Key commands

```bash
make api                    # FastAPI :8080 — healthz/metrics + POST /rpc/<method> (orca RPC; cần Wakii đang mở, BRIDGE_TOKEN env)
make contracts-gen          # regenerate TS/Py/Rust clients; make contracts-check = drift gate
make test                   # backend pytest on local PG (AGENTOPS_TEST_PG_URL; test-eks = dormant target)
make ci                     # install deps + tooling tests (mirror of .gitlab-ci.yml)
cd services/ui-v2 && npm run check:fe && npm run test
cd services/bff && npm run check
```

## Conventions

- **Lint/gate:** ruff (`py312`, line-length 100); `.githooks/pre-commit` is the single local gate
  (A secret scan · B FE/BFF eslint · B2 jargon · B3 tokens · B4 i18n · C guardrails · F
  error-contract baseline · G contracts drift). Install: `bash scripts/install-pre-commit.sh`.
- **PG only** (runtime + test); no SQLite. Migrations idempotent, entry `services/runtime/migrate.py`.
- **LLM:** tiers via `LLM_{PROVIDER,BASE_URL,MODEL,...}_<TIER>` → config only, no hardcoded
  default model; self-hosted openai_compat first; no silent failover to external providers;
  guard + redact before the model; policy is data (`guard/default_policy.json`).
- **Branch/commit:** commit only after the user tested and confirmed; conventional commits, one
  scoped unit, author = own git identity, NO AI attribution lines; push only when asked.
  Feature branch off `ci`, MR with `Closes #<issue>`.
- **UI copy:** display strings via `t()` (ADR-0100); no v2 jargon (`contracts/naming-map.json`).

## Operating rules — B chốt 2026-12-22 (bắt buộc, mọi bot/agent repo này)

- **Điều hành qua portal:** mọi việc điều hành project qua **Portal AgentOS** (ui-v2 + api :8080),
  không qua Wakii app. Portal = thin wrapper điều phối orca (task/DAG của orca là nguồn sự thật);
  portal chỉ giữ registry (organizations, org_members, org_repos, tickets, task_owners).
- **Mô hình:** 1 dự án = 1 organization = nhân viên (NGƯỜI dùng portal) + bots (agent tự động).
  Bot gắn project (`org_bots` — đang xây). Captain = MỘT agent điều phối, không phải hệ bot riêng;
  hệ team/room bot cũ retired.
- **Worktree:** task epic → worktree riêng `epic-*` (`worktree.create`). Task nhỏ → worktree main
  TUẦN TỰ (không song song trên main); xong = nhánh + MR vào `ci`, không merge thẳng.
- **Harness:** task của org chỉ sinh từ `POST /harness/tickets` (route `fullflow | quickfix |
  discovery`); DAG do expander sinh theo template — không `orchestration.taskCreate` ngoài harness.
  Quickfix per repo tuần tự; watchdog (`GET /harness/watchdog`) báo vi phạm vào "Cần bạn".
- **Dispatch:** cần bot nhận → `botId` (orcaSessionId từ `agent.list`) + `inject: true` (bot
  done/idle không dậy nếu thiếu inject). Task không gắn bot → để `ready` trong DAG.
- **Phạm vi dữ liệu:** nhân viên chỉ thấy org mình tham gia, chỉ thao tác task của mình
  (`task_owners`); repo của ticket phải ⊆ `org_repos`. Gate resolve phải ghi `gate_decisions`
  với `decided_by` = người thật.
