# AgentOps — FRT AIX-BO

> AI-native agent & workflow platform for FPT Retail finance/tax (multi-tenant: FPTShop, Long Châu).
> Nền tảng agent & quy trình AI-native cho nghiệp vụ tài chính/thuế của FPT Retail (đa tenant: FPTShop, Long Châu).

**👉 New here? Read the full onboarding guide (EN/VI): [`docs/onboarding.html`](docs/onboarding.html)**
**👉 Người mới? Đọc tài liệu onboarding song ngữ: [`docs/onboarding.html`](docs/onboarding.html)**

**🏛 System architecture & overview (consolidated, current): [`docs/agentops-platform-architecture.html`](docs/agentops-platform-architecture.html)** — kiến trúc + tổng quan toàn dự án, cập nhật theo code, có doc-map tới các spec/ADR chi tiết.

**🗺 System architecture (interactive diagram): [`docs/architecture/agentops-system-architecture.html`](docs/architecture/agentops-system-architecture.html)** — sơ đồ toàn hệ thống bấm được (58 thành phần → đường dẫn code, 9 luồng chạy, Harness L3 theo 7 thành phần).

---

## Quick start · Khởi động nhanh

Bring up the whole stack on a local **kind** cluster (idempotent — creates the cluster, installs Postgres/Keycloak/Temporal/MinIO + the app):

Dựng toàn bộ stack trên cluster **kind** local (idempotent — tạo cluster, cài Postgres/Keycloak/Temporal/MinIO + app):

```bash
bash infra/helm/bootstrap/install-all.sh

kubectl get pods -n ho-agentops          # api / ui / worker
kubectl get pods -n ho-agentops-infra    # backing services
```

Open the app at **https://agentops.test** (the bootstrap adds the `/etc/hosts` entry).
Log in with any seed user — password `demo` (e.g. `finance.lead`).

Mở app tại **https://agentops.test** (bootstrap tự thêm `/etc/hosts`).
Đăng nhập bằng user mẫu — mật khẩu `demo` (vd `finance.lead`).

### Lighter loop (no kind) · Vòng lặp nhẹ (không kind)

```bash
make infra-up      # Postgres/Keycloak/Temporal/MinIO via docker compose
make api-up        # FastAPI on :8080
make ui-up         # Vite dev server on :5173
make help          # all targets
```

### Redeploy a change · Triển khai thay đổi

```bash
./scripts/deploy-fast.sh api ui-v2 # rebuild image + roll pods (~30s)
```

---

## Tests · Kiểm thử

```bash
.venv/bin/python -m pytest services -x -ra        # backend (use the Python 3.12 venv)
cd services/ui-v2 && npm run test                 # frontend unit (vitest)
cd services/ui-v2 && npm run e2e:kb               # KB golden E2E (playwright)
```

---

## Repo layout · Cấu trúc

| Path | What · Nội dung |
|------|------|
| `services/api` | FastAPI server (routes, auth, config) |
| `services/runtime` | Temporal worker, browser record/replay, session vault, AI, DB migrations |
| `services/ui-v2` | Portal frontend — Vite + React + TS + Tailwind v4 (the only FE tree) |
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
