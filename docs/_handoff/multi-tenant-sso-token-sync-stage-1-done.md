# multi-tenant-sso-token-sync — Stage 1 done (2026-12-09)

Chưa commit, chưa push ở cả ba repo. Không đụng Keycloak hay Aegis đang chạy.

## K-1 — frt-keycloak (`tmp/wt-kc-1`, nhánh `feat/1-multi-tenant-token-sync`)
Module `keycloak/exchanged-token-store/`:
- Mới: `MultiTenantTokenSyncService`, `MultiTenantTokenSyncAuthenticator`, `MultiTenantTokenSyncAuthenticatorFactory`
  (id `multi-tenant-token-sync`), `MultiTenantSyncConfig`, `TenantHttp`, `JdkTenantHttp`,
  `META-INF/services/org.keycloak.authentication.AuthenticatorFactory`; test `MultiTenantTokenSyncServiceTest`,
  `MultiTenantTokenSyncAuthenticatorTest`, `SyncFixtures`.
- Sửa: `StoreExchangedTokenProvider.java` (gọi sync sau `ExchangedTokenStore.store`), `README.md`. `pom.xml` không đổi.
- Cấu hình authenticator: `tenantListBaseUrl`, `tenantIdpMap` (CSV hoặc JSON), `timeoutMs` (mặc định 2500, là tổng ngân sách
  cho cả hai lời gọi, trần 10000), `syncOnTokenExchange` (mặc định tắt; luồng Embed đọc cấu hình của execution này trong
  Post Broker Login flow của IdP nguồn).
- Gate: `mvn -B test` → `Tests run: 46, Failures: 0, Errors: 0, Skipped: 0`, BUILD SUCCESS (orchestrator chạy lại).
- Toolchain: Temurin JDK 17 ở `~/.local/share/jdk17`, Maven 3.9.9 ở `~/.local/share/maven39`. API Keycloak 24.0.5 kiểm bằng `javap`.

## X-1 — aegis (`tmp/wt-aegis-545`, nhánh `feat/545-cross-tenant-fallback`)
- `token-exchange-svc`: `src/domain/legacy.ts`, `src/domain/minter.ts`, `src/config.ts`, `test/legacy.test.ts`, `test/tool-tokens-v2.test.ts`.
- `kong-routes`: `platform/environments.yaml` (ci bật `lcSso.crossTenantFallback`; `sso-authentication` vào `lcSso.clientId` ci + prod),
  `scripts/build.py`, `tests/lc_sso_client_test.py`, `tests/embed_tenant_test.py`.
- Hợp đồng: `tool-tokens.json` v2 có `lcSso.crossTenantFallback: true` chỉ khi bật; `tenantFrom` thêm giá trị `cross-tenant-fallback`.
- Mã lỗi mới (R-9): `lc_sso_cross_tenant_expired`, chỉ ở nhánh fallback.
- Gate: `npm test` → 6 suite, 86 test xanh; `npm run typecheck` exit 0; `build.py lint` ok (orchestrator chạy lại).

## Lệch so với spec / còn mở cho stage 2
1. Aegis: 401/403 ở nhánh fallback vẫn ra `lc_sso_forbidden` (fail-closed, mã khác `lc_sso_not_available`); 404 chỉ coi là
   "chưa liên kết" ở nhánh fallback. Cần B hoặc reviewer chốt.
2. Aegis: Kong AI chỉ kiểm `client_id`; chưa ép `amr = switch_tenant` cho `sso-authentication` (cần đổi schema plugin + phát hành image).
3. Aegis: tài liệu `docs/guide/**` chưa cập nhật (bảng `environments.yaml`, bảng mã lỗi, câu "sai chuỗi bị từ chối").
4. Keycloak: sync chạy trong transaction của lần đăng nhập; lỗi lúc commit (hai lần đăng nhập đồng thời cùng thêm một link)
   vẫn có thể làm hỏng lần đăng nhập đó. Đã ghi trong README, cần đo ở K-2.
5. Chưa đo: Keycloak 24 trả gì ở `/broker/<idp>/token` khi token lưu đã hết hạn, không có refresh token.
6. Chưa chạy: test Kong dựa trên docker (`*_kong_test.py`, `pre_function_test.py`); integration test `it/` của frt-keycloak.

## Sau review Pass 1 (2026-12-09)
Chi tiết ở spec §Reviewer Log. Số test sau sửa: frt-keycloak `mvn -B test` 63/63; aegis `token-exchange-svc` 97/97,
`authz-svc` 366/366, typecheck sạch, `build.py lint` ok, vòng test kong-routes 63 file xanh.
- Mục 1 ở trên: giữ nguyên, có kiểm trong test. Mục 3 (tài liệu aegis): đã cập nhật. Mục 4: đường authenticator đã tách
  transaction riêng; đường Embed còn giới hạn. Mục 5: theo bytecode Keycloak 24.0.5 trả nguyên chuỗi đã lưu, không kiểm hạn.
- Thêm: aegis chỉ fallback khi IdP đăng nhập thuộc `lcSso.tenants`; mã từ chối đi qua header `x-exchange-reason`.
- Chưa chạy: test plugin `frt-token-bridge` (docker), `it/` của frt-keycloak. Chưa có review Pass 2 trên phần sửa.
- Ràng buộc thứ tự: nhánh aegis bật cờ cho ci, không merge trước khi SPI lên Keycloak CI.
