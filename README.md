# AgentOps — FRT AIX-BO

> AI-native agent & workflow platform for FPT Retail finance/tax (multi-tenant: FPTShop, Long Châu).
> Nền tảng agent & quy trình AI-native cho nghiệp vụ tài chính/thuế của FPT Retail (đa tenant: FPTShop, Long Châu).

**👉 New here? Read the full onboarding guide (EN/VI): [`docs/onboarding.html`](docs/onboarding.html)**
**👉 Người mới? Đọc tài liệu onboarding song ngữ: [`docs/onboarding.html`](docs/onboarding.html)**

**🏛 System architecture & overview (consolidated, current): [`docs/agentops-platform-architecture.html`](docs/agentops-platform-architecture.html)** — kiến trúc + tổng quan toàn dự án, cập nhật theo code, có doc-map tới các spec/ADR chi tiết.

**📋 Project status (tasks · bugs · tech-debt · open questions): GitLab Issues of `frt-public-projects/aix-bo/agentos`** (labels `kind::`/`P1-3`/`status::`/`area::`, milestone = spec slug — rules G10 + P8.2; every commit names its issue, hook `.githooks/commit-msg`). [`docs/project/tracker.html`](docs/project/tracker.html) / [`TECHDEBT.md`](docs/techdebt/TECHDEBT.md) are frozen history (2026-10-30) · [sơ đồ kiến trúc tô màu](docs/project/architecture-status.html).

**🗺 System architecture (interactive diagram): [`docs/architecture/agentops-system-architecture.html`](docs/architecture/agentops-system-architecture.html)** — sơ đồ toàn hệ thống bấm được (58 thành phần → đường dẫn code, 9 luồng chạy, Harness L3 theo 7 thành phần).

---

## Quick start · Khởi động nhanh

AgentOS v3 runs on its **own** kind cluster named `agentos` — completely separate
from AgentOps v2 (cluster `ho-agentops`), which keeps host ports 80/443. This one
listens on **8080/8443**, so both can run side by side on one machine.

AgentOS v3 chạy trên cluster kind **riêng** tên `agentos` — tách hoàn toàn khỏi
AgentOps v2 (cluster `ho-agentops`, giữ cổng 80/443). Cluster này dùng
**8080/8443** nên hai hệ chạy song song được trên cùng một máy.

```bash
bash infra/helm/bootstrap/install-all.sh     # idempotent: cluster + infra + apps

kubectl --context kind-agentos get pods -n agentos         # api · ui-v2 · worker(+browser) · bff · edge-gateway
kubectl --context kind-agentos get pods -n agentos-infra   # Postgres(pgvector) · Keycloak · Temporal · MinIO · Redis · OTel
```

Reach it **without editing `/etc/hosts`** (the bootstrap deliberately needs no `sudo`):

Truy cập **không cần sửa `/etc/hosts`** (bootstrap cố ý không dùng `sudo`):

```bash
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz   # {"status":"ok"}
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/              # portal
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/bff/healthz   # BFF
```

For a browser, add the hosts entry yourself: `127.0.0.1 agentos.test`, then open
**https://agentos.test:8443** (self-signed cert → accept the warning).

Muốn mở bằng browser thì tự thêm `127.0.0.1 agentos.test` vào `/etc/hosts`, rồi vào
**https://agentos.test:8443** (chứng chỉ tự ký → bấm chấp nhận).

> `/api/metrics` and `/bff/metrics` return **403 at the ingress** by design — metrics
> are unauthenticated for in-cluster scrapers only. The realm `agentos` itself ships **no
> seed users** (it is also the prod artifact; real identity comes from the v2→v3 ETL,
> ADR-0069 §4). For a local demo login run `python3 infra/keycloak/seed-local-users.py --apply`
> (7 synthetic users), then `.venv/bin/python scripts/demo/seed_v3_demo.py` for demo data —
> accounts + walkthrough: `docs/demo/agentos-v3-local-demo.html`.
>
> `/api/metrics` và `/bff/metrics` **403 ở ingress** (có chủ đích). Realm `agentos`
> tự nó **không ship user mẫu** (cũng là artifact prod; danh tính thật đến từ ETL v2→v3,
> ADR-0069 §4). Muốn đăng nhập demo local: chạy `python3 infra/keycloak/seed-local-users.py --apply`
> (7 user tổng hợp) rồi `.venv/bin/python scripts/demo/seed_v3_demo.py` — tài khoản + kịch bản:
> `docs/demo/agentos-v3-local-demo.html`.

### Lighter loop (no kind) · Vòng lặp nhẹ (không kind)

```bash
make infra-up      # Postgres/Keycloak/Temporal/MinIO via docker compose
make api-up        # FastAPI on :8080
make ui-up         # Vite dev server on :5173
make help          # all targets
```

### Redeploy a change · Triển khai thay đổi

```bash
./scripts/deploy-fast.sh                      # all 5 services in parallel
./scripts/deploy-fast.sh api ui-v2            # rebuild image + roll pods
./scripts/deploy-fast.sh --helm bff           # when values/templates changed
FAST_NO_BUILD=1 ./scripts/deploy-fast.sh api  # just restart pods
```

Targets: `api · ui-v2 · worker · bff · edge-gateway · all` (`worker` rolls the
Temporal worker **and** the browser pool). The script refuses to run against any
cluster/namespace/context whose name contains `agentops` — v2 is never a target.

Mục tiêu: `api · ui-v2 · worker · bff · edge-gateway · all`. Script **từ chối chạy**
nếu cluster/namespace/context có chữ `agentops` — không bao giờ chạm v2.

---

## Tests · Kiểm thử

```bash
# Backend — PostgreSQL only, there is no SQLite path. Point the harness at the
# agentos cluster's Postgres (AGENTOPS_TEST_PG_URL keeps its v2 name on purpose:
# ADR-0069 §6 carve-out #2 — it is the harness's variable, not app config).
kubectl --context kind-agentos port-forward -n agentos-infra pod/postgres-postgresql-0 5433:5432 &
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5433/agentos \
  .venv/bin/python -m pytest services -x -ra
# Full suite → go through the kubectl port-forward above. The local `agentos-test-pg`
# container's published port (127.0.0.1:5434) is for single-file / chunked runs only:
# a full run through it gets thousands of phantom `server closed the connection
# unexpectedly` errors from the Docker publish path (TD-0435), not real failures.
# Bộ đầy đủ → qua port-forward ở trên; cổng 5434 chỉ cho chạy từng file / chia chunk.

cd services/ui-v2 && npm run check:fe && npm run test   # portal: lint + types + vitest
cd services/bff   && npm run check                      # BFF: tsc + eslint + vitest
cd services/edge-gateway && cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test
cd services/ui-v2 && npm run e2e:kb                     # KB golden E2E (playwright)
```

### One command for every local E2E lane · Một lệnh chạy hết E2E local

```bash
make e2e-local-quick    # golden2 · teach_byot · device1 · device2 · parity   (~10 min)
make e2e-local          # the same + the real-model Playwright lanes (teach, kb)

bash scripts/e2e-local.sh --list                  # what each lane covers
bash scripts/e2e-local.sh --only golden2,parity   # or --skip device2 (needs a GUI)
```

Runs every lane **sequentially through the real ingress** (`https://agentos.test:8443`,
rules §5.8), pre-flights the cluster (pods Ready · `/api/healthz` + `/bff/healthz` 200 in
<3s · the Postgres port-forward `teach_byot_e2e.py` needs), and applies the known kind
heal runbook (kindnet → coredns + BFF, TD-0575) when the ingress stalls — a lane that
died on infrastructure is retried **once** after a heal and marked as such, a lane that
failed an assertion is never retried. Per-lane logs land in `tmp/e2e-local/<ts>/`, the run
ends with a `lane | PASS/FAIL | checks | time | log` table, and exits non-zero on any FAIL.

Chạy tuần tự **qua ingress thật**, tự kiểm tra cụm trước, tự chữa sự cố kindnet đã biết
(TD-0575); lane chết vì hạ tầng được chạy lại **đúng 1 lần** sau khi chữa (ghi rõ), lane
sai do sản phẩm **không** bao giờ retry. Log từng lane ở `tmp/e2e-local/<ts>/`, cuối có
bảng tổng kết, có FAIL thì exit ≠ 0.

---

## Repo layout · Cấu trúc

| Path | What · Nội dung |
|------|------|
| `services/api` | FastAPI server (routes, auth, config) |
| `services/runtime` | Temporal worker, browser record/replay, session vault, AI, DB migrations |
| `services/ui-v2` | Portal frontend — Vite + React + TS + Tailwind v4 (the only FE tree) |
| `services/bff` | BFF — Fastify token handler / data-shaping tier (ADR-0068) |
| `services/edge-gateway` | Edge Gateway — device WSS fan-out, Rust/axum (ADR-0066) |
| `apps/cowork` · `apps/cowork-extension` | RAI Cowork desktop client (Tauri) · Chrome extension |
| `contracts/` | Contract-first schemas + generated TS/Python/Rust clients |
| `services/domain` · `services/tests` | Domain logic · backend tests |
| `infra/` | kind config, Helm bootstrap, docker-compose, Keycloak realm |
| `scripts/` | Deploy, lint guardrails, ops scripts |
| `docs/` | `agentops-platform-architecture.html` (consolidated overview), `onboarding.html`, `conventions/` (canonical rules), `specs/`, `adr/`, `architecture/`, `runbook/` |

---

## Working rules · Quy tắc làm việc

1. **Plan first** — write a spec in `docs/specs/<slug>.html` before a feature/large change. · Lập kế hoạch trước.
2. **Code-health guardrails** — install once: `bash scripts/install-pre-commit.sh`. · Cài hook guardrails.
3. **Security scan** the diff before every commit/push (no exceptions). · Quét bảo mật mọi diff.
4. **Follow `docs/conventions/`** (FE/BE/API/UX); deviations need an ADR. · Theo convention chuẩn.
5. **Branch off `ci`** (integration branch), open a Merge Request into `ci`, get review before merge; CI is **opt-in** (`RUN_CI=true`, never auto-created — see [`docs/devops-deployment/cicd-pipeline.md`](docs/devops-deployment/cicd-pipeline.md) §1.1), so attach the gates you actually ran. · Tách nhánh, mở MR, có review rồi merge; CI là **opt-in** (`RUN_CI=true`, không tự tạo), gắn bằng chứng gate đã chạy.

See [`docs/onboarding.html`](docs/onboarding.html) for the full guide, troubleshooting, and a first-day checklist.
Xem [`docs/onboarding.html`](docs/onboarding.html) để có hướng dẫn đầy đủ, xử lý sự cố, và checklist ngày đầu.
