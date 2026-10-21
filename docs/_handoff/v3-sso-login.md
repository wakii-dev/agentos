# v3-sso-login — Execution Prompt
> Plan: docs/specs/v3-sso-login.html (B duyệt 2026-10-21 qua chat) · Stages: 3 · Deliverables: R-1…R-8

## TASK
Đăng nhập bằng SSO công ty (realm `ain-dev`, IdP `frt-identity` / `frt-identity-lc`) trên Portal và Cowork, đi qua BFF (ADR-0068). Đồng thời đóng lỗ hổng tenant TD-0628 và thêm UI admin để cấu hình danh sách IdP.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos`, nhánh `feat/v3-sso-login`, tách từ `origin/ci` `e396bc6`. Không có upstream (push bằng `-u origin feat/v3-sso-login`).

## CONTEXT
- Code v2 tham chiếu: `/Users/koi/Documents/workspaces/frt-aix-bo` (chỉ đọc). Có `Login.tsx`, `lib/oidc.ts`, `AuthCallback.tsx`, `routes_auth.py:27-67`, `auth.py:307-368`, `infra/keycloak/README.md:105-200`.
- BFF v3 đã có code + PKCE: `services/bff/src/authRoutes.ts:224-314`, `oidc.ts:114-150`. Trên CI đã cấu hình client `agentos-bff`.
- Kind: `kind-agentos`, ingress `https://agentos.test:8443`. Test PG **chỉ** dùng cổng 5434, chạy `-n 0`. **5433 là v2 đang chạy thật, CẤM dùng.**

## QUYẾT ĐỊNH B
- OQ-1: dùng chung mapper và luồng broker trên `ain-dev`.
- OQ-2: CI giữ form mật khẩu.
- OQ-3: allow-list IdP lưu ở DB cấp nền tảng, có UI admin (R-8).
- OQ-4: đóng phần SSO của T-5/OQ-41 khi E2E trên CI đạt.

## STAGES
- **S1** (song song):
  - **A — R-1 tenant + realm:**
    - code: `services/api/auth_claims.py`, `infra/keycloak/**`;
    - test: `services/tests/test_auth*`, `test_provision_keycloak_user_profile.py`.
  - **B — API:** R-2 + R-5 + R-8 backend.
    - `services/api/routes_auth.py`, config IdP (`config_infra.py`), store mới cho cấu hình IdP ở cấp nền tảng, migration, API admin có audit;
    - `contracts/openapi/agentos-core.yaml` + `make contracts-gen`;
    - test.
- **S2** (song song, đọc hợp đồng từ S1-B):
  - **C — BFF:** `services/bff/src/**`. Gồm R-3, R-4, `/bff/auth/providers`.
  - **D — ui-v2:**
    - `services/ui-v2/src/pages/Login.tsx` + trang lỗi, theo R-2/R-4;
    - `lib/api.ts` (đăng xuất theo `end_session_url`);
    - panel admin "Đăng nhập SSO" ở `/admin/settings` (R-8);
    - guide VN/EN.
  - **E — Cowork R-7:** `apps/cowork/**`. Kèm R-6 dry-run provision cho `ain-dev`, xuất ra báo cáo, không chạy thật.
- **S3:** deploy kind → E2E (IdP giả lập trên Keycloak local) → toàn bộ lane hồi quy → senior review → quét → commit theo vùng → push + MR → B thử SSO thật trên CI.

## FINAL EXIT
R-1…R-8 ✅ · lane kind xanh · review 0 P0–P1 · scan CLEAN · MR.
