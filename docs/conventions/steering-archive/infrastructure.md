---
inclusion: always
---

# Infrastructure Rules — Postgres-only, Production-like (frt-aix-bo)

> **↑ Application của north-star `harness-first.md`** (Harness / AI Agent OS) — nền prod-like (L1) để **Harness (L3) chạy thật**; mock/shortcut che khuất hành vi harness là vi phạm. Áp rule dưới trong khung đó.

> **Hard rule** — Loaded mỗi session. Local dev = production-like; không shortcut "for convenience".
> Vi phạm = **BLOCK** trước commit.
>
> **Ngăn lỗi:** SQLite-fallback che bug Postgres-only (int→BOOLEAN, `dict_row`, NaN→JSON); mock infra cho false-pass; file-based state đọc at runtime.

## 1. Invariant

- **PostgreSQL DUY NHẤT** — KHÔNG SQLite dưới bất kỳ hình thức (dev/test/fallback). Có SQLite path → **xoá**, không giữ "for convenience".
- **Production-like always** — local chạy trên **kind cluster** + Helm charts giống prod; full infra (PostgreSQL, Keycloak, Temporal, MinIO, OTel, Ingress). Connect **THẬT**, không mock.
- **No file-based state** — workflow / agent config / user data → **Database**. File JSON chỉ làm **seed** (import 1 lần on bootstrap), KHÔNG đọc at runtime để serve API. Artifact (Excel/PDF) → **MinIO**, không local FS.
- **Security context:** `readOnlyRootFilesystem: true`, `runAsNonRoot: true`. Config qua env (ConfigMap/Secret), không hardcode.

## 2. Anti-pattern CẤM (BLOCK)

- ❌ SQLite / in-memory DB "for convenience" hay test fallback.
- ❌ Mock infra service thay vì connect container thật (→ false-pass).
- ❌ Đọc file JSON at runtime để serve API response.
- ❌ Hardcode config thay vì env/ConfigMap/Secret.
- ❌ Migration non-idempotent (thiếu `IF NOT EXISTS`) hoặc hard delete (phải soft-delete bằng status column).

## 3. Conformance gate — DB conventions (bắt buộc)

- Schema change qua migration script **idempotent** (`IF NOT EXISTS`).
- Driver: **`psycopg`** (sync) — không ORM.
- **JSONB** cho flexible config (validate ở application layer theo JSON Schema).
- Timestamp: **`TIMESTAMPTZ`** (UTC), ISO 8601.
- **Soft-delete** (status column) thay hard delete.

## 4. Canonical references

- Cluster + infra bootstrap: `infra/kind/cluster.yaml`, `infra/helm/bootstrap/install-all.sh`.
- Deploy / redeploy / E2E-on-kind: xem `deploy.md` (cùng thư mục).

## 5. Khi nghi ngờ — hỏi, đừng đoán

Nếu một shortcut có vẻ cần (SQLite, mock service, file-state), **HỎI trước** — gần như luôn có cách production-like.
