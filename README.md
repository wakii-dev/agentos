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

The **only** dev/E2E environment is the shared AWS EKS cluster (rule G13): context
**`eks-agentos-dev`** from its own kubeconfig `~/.kube/agentos-eks-dev.yaml`, namespaces
`agentos` / `agentos-infra`, auth = the CI realm (spec `dev-env-eks`). Images are built by the
**in-cluster BuildKit** and the backend suite runs as a **Job with its own PG** — this machine
needs only the docker CLI + buildx plugin as clients, no daemon, no local cluster. The local kind
cluster and the `agentos-test-pg` container were removed 2026-10-30 (GitLab #1579).

Môi trường dev/E2E **duy nhất** là cụm AWS EKS dùng chung (luật G13): context
**`eks-agentos-dev`** (kubeconfig riêng `~/.kube/agentos-eks-dev.yaml`), namespace `agentos` /
`agentos-infra`, xác thực qua realm CI. Image build bằng BuildKit **trong cụm**, pytest backend
chạy như **Job có PG riêng** — máy dev chỉ cần docker CLI + plugin buildx, không daemon, không
cụm local. Cụm kind và container `agentos-test-pg` đã gỡ ngày 2026-10-30 (GitLab #1579).

```bash
bash infra/helm/bootstrap/install-all.sh --target eks     # idempotent: infra + apps
KUBECONFIG=~/.kube/agentos-eks-dev.yaml kubectl --context eks-agentos-dev get pods -n agentos
```

Reach it through an ingress port-forward until the public route is mapped (Cloudflare):

Truy cập qua port-forward ingress cho tới khi DevOps map tên miền (Cloudflare):

```bash
kubectl --context eks-agentos-dev port-forward -n ingress-nginx svc/ingress-nginx-controller 18443:443 &
curl -sk --connect-to dev-agentos.frt.vn:443:127.0.0.1:18443 https://dev-agentos.frt.vn/api/healthz
```

> `/api/metrics` and `/bff/metrics` return **403 at the ingress** by design — metrics
> are unauthenticated for in-cluster scrapers only. Accounts come from the CI realm
> (`DEV_EKS_OIDC_ISSUER`); E2E accounts from `tmp/dev-eks/secrets/e2e-users.json` (0600,
> never committed).
>
> `/api/metrics` và `/bff/metrics` **403 ở ingress** (có chủ đích). Tài khoản lấy từ realm CI;
> tài khoản E2E ở `tmp/dev-eks/secrets/e2e-users.json` (0600, không commit).

### Process-only loop · Vòng lặp chỉ chạy tiến trình

```bash
make ui-up         # Vite dev server on :5173 (no infra on this machine — G13)
make help          # all targets
```

### Redeploy a change · Triển khai thay đổi

```bash
./scripts/deploy-fast.sh                      # all 5 services: in-cluster build + push + roll
./scripts/deploy-fast.sh api ui-v2            # rebuild image + roll pods
./scripts/deploy-fast.sh --helm bff           # when values/templates changed
FAST_NO_BUILD=1 ./scripts/deploy-fast.sh api  # this commit's pushed tag + restart pods
```

Targets: `api · ui-v2 · worker · bff · edge-gateway · all` (`worker` rolls the
Temporal worker **and** the browser pool), plus `e2e` (the in-cluster E2E runner image). The
script refuses any context other than `eks-agentos-dev` and anything named `agentops`.

Mục tiêu: `api · ui-v2 · worker · bff · edge-gateway · all` (+ `e2e`). Script **từ chối chạy**
với context khác `eks-agentos-dev` hoặc tên có chữ `agentops` — không bao giờ chạm v2.

---

## Tests · Kiểm thử

```bash
# Backend — PostgreSQL only, no SQLite path: a Job on dev EKS (in-cluster image build + an
# ephemeral PG sidecar); results in tmp/test-eks/<run>/ (pytest.log, junit.xml).
DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh            # services -n 8
DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests -k kb -n 4
#   (DEV_EKS_TEST_IMAGE_REPO until DevOps creates frt/agentos/agentos-test; also `make test-eks ARGS=…`)

cd services/ui-v2 && npm run check:fe && npm run test   # portal: lint + types + vitest
cd services/bff   && npm run check                      # BFF: tsc + eslint + vitest
cd services/edge-gateway && cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test
```

### One command for every E2E lane · Một lệnh chạy hết E2E

```bash
make e2e-local-quick                              # the quick lanes on dev EKS
make e2e-local                                    # + the real-model lanes (teach, kb, …)
bash scripts/e2e-local.sh --in-cluster --quick    # same lanes as a Job inside the cluster
                                                  # (image: ./scripts/deploy-fast.sh e2e)
bash scripts/e2e-local.sh --list                  # what each lane covers
bash scripts/e2e-local.sh --only golden2,parity   # or --skip device2 (needs a GUI)
```

Runs every lane **sequentially through the real ingress** (`https://$DEV_EKS_HOST` through a
local ingress port-forward, or in-cluster), pre-flights the env (pods Ready · `/api/healthz` +
`/bff/healthz` 200 in <3s), re-opens the port-forward once when the ingress stops answering — a
lane that died on infrastructure is retried **once** after that and marked as such, a lane that
failed an assertion is never retried. Per-lane logs land in `tmp/e2e-local/<ts>/`, the run ends
with a `lane | PASS/FAIL | checks | time | log` table, and exits non-zero on any FAIL.

Chạy tuần tự **qua ingress thật**, tự kiểm tra môi trường trước; lane chết vì hạ tầng được chạy
lại **đúng 1 lần** (ghi rõ), lane sai do sản phẩm **không** bao giờ retry. Log từng lane ở
`tmp/e2e-local/<ts>/`, cuối có bảng tổng kết, có FAIL thì exit ≠ 0.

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
| `infra/` | Helm charts + bootstrap (dev EKS), EKS manifests (`infra/eks/`), Keycloak realm |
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
