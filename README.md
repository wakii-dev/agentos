# AgentOS — AI Software Company OS

> Nền tảng vận hành "công ty phần mềm AI": 1 dự án = 1 team bot (captain + workers), mọi người
> giao việc lên để bot tự làm việc. Core runtime là **orca/Wakii** (headless daemon + RPC);
> repo này giữ **donor skeleton** (các khối harness còn dùng lại của AgentOS cũ) và
> **orca RPC facade** gộp trong api (`POST /rpc/<method>` — cầu chuẩn hoá để AgentOS dùng toàn bộ chức năng của orca).

## Thành phần

| Path | Nội dung |
|------|----------|
| `services/api/orca_rpc.py` | HTTP → orca Unix-socket RPC facade (`POST /rpc/<method>` 1:1, streaming → SSE, PTY → WS — các task sau). Spec: `docs/specs/orca-bridge.html`. |
| `services/runtime/ai/` | Donor harness: LLM gateway theo tier, guard (input/output, policy-as-data), redactor PII, audit + `ai_invocations`, eval (guard bake-off). |
| `services/api/` | FastAPI tối giản (healthz / health / metrics) — khung auth/RBAC giữ lại làm donor. |
| `services/runtime/migrations/` | PG migrations idempotent (đường migrate giữ nguyên). |
| `services/ui-v2/` | Portal skeleton (AppShell, router, typed client, token design system) — FE duy nhất. |
| `services/bff/` | Fastify BFF (token handler / data shaping). |
| `contracts/` | Contract-first schemas + clients sinh ra TS/Python/Rust (`make contracts-gen`). |
| `infra/` | Helm chart `agentos-api`, EKS manifests, Keycloak, Dockerfiles. |
| `docs/specs/` | Spec duy nhất đang sống: `orca-bridge.html` (+ `_template.html`). |

Bề mặt sản phẩm cũ (teach wizard, workflows, KB/FAQ, devices/cowork, edge-gateway, temporal DAG,
Jenkins release) **đã xoá** trong đợt dead-code cleanup — xem spec `docs/specs/orca-bridge.html`
§Context cho quyết định kiến trúc (orca = core duy nhất, AgentOS = donor).

## Dev commands

```bash
make api                   # FastAPI :8080 (BRIDGE_TOKEN env) — cần orca runtime đang chạy
make contracts-gen         # sinh lại client TS/Py/Rust từ contracts/
make contracts-check       # fail nếu generated lệch schema
make test                  # backend pytest trên PG local (Homebrew; không docker/k8s)
make ci                    # cài deps + chạy tooling tests (mirror CI)
cd services/ui-v2 && npm run check:fe && npm run test
cd services/bff && npm run check
```

## Working rules

1. **Spec first** — spec HTML từ `docs/specs/_template.html` cho mọi thay đổi kiến trúc; duyệt qua `approve spec <slug>`.
2. **Pre-commit hook** — cài 1 lần: `bash scripts/install-pre-commit.sh` (secret scan, guardrails, contracts, FE gates).
3. **Security scan** diff trước mọi commit/push; không `--no-verify`.
4. **Không trỏ gì vào cluster `ho-agentops`** (sản phẩm khác, đang chạy trên máy dev); mọi kubectl/helm ghi `--context eks-agentos-dev`.
5. Commit sau khi user đã test và xác nhận; conventional commit, không dòng attribution AI.
