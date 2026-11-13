# v3-overnight-fe-device — Stage 1A (TO-1A) DONE

> Spec: `docs/specs/v3-overnight-fe-device.html` **R-2** (đã duyệt) · Nhánh: `feat/v3-overnight-fe-device`
> Phạm vi: **CHỈ R-2** — màn Portal "Thiết bị": danh sách máy + liên kết máy mới + cấp quyền thư mục + thu hồi.
> **Không commit, không push** (orchestrator commit sau khi verify). Không mint endpoint backend nào.

## 1. Exit gate (chạy thật, dán nguyên văn)

```
$ cd services/ui-v2 && npx tsc --noEmit
tsc: OK                                  (exit 0, không output)

$ npx vitest run src/pages/Devices.test.tsx
 ✓ src/pages/Devices.test.tsx (20 tests) 1312ms
 Test Files  1 passed (1)
      Tests  20 passed (20)

$ npm run lint
> agentos-ui-v2@0.1.0 lint
> eslint src --max-warnings=0
                                         (exit 0, 0 warning — --max-warnings=0)
```

Toàn bộ suite FE: **536/536 xanh** (run #2). Run #1 có 1 đỏ ở `WorkflowRun.upload.test.tsx`
— **flake có sẵn, không phải hồi quy của 1A**: file đó không nằm trong diff của tôi và không
import bất kỳ file nào tôi tạo; chạy riêng 2/2 xanh; full run #2 536/536 xanh. Đã ledger
**TD-0581** (P3) thay vì sửa ngoài phạm vi (rules §10).

### Red-when-reverted (test có răng, không chỉ render)

| Gỡ bản sửa | Test đỏ |
|---|---|
| `osLabel` bỏ luật "không hiện `ver: unknown`" → `info.ver ?? ""` | `… (không lộ enum)` ĐỎ |
| Bỏ `rows.filter(r => r.root.trim())` trong PUT grants | `… một PUT, bỏ dòng trống` ĐỎ |

Cả hai đã restore; gate chạy lại xanh sau khi restore.

## 2. Files changed

| File | LOC | Budget | Ghi chú |
|---|---|---|---|
| `services/ui-v2/src/lib/devicesApi.ts` | 233 | ≤500 (ts) | **MỚI** — typed client duy nhất + nhãn VI + bóc lỗi |
| `services/ui-v2/src/pages/Devices.tsx` | 276 | ≤300 (tsx) | **MỚI** — danh sách + lọc + phân trang keyset |
| `services/ui-v2/src/pages/DevicesDialogs.tsx` | 219 | ≤300 | **MỚI** — hộp thoại cấp thư mục + thu hồi |
| `services/ui-v2/src/pages/DevicesPairDialog.tsx` | 151 | ≤300 | **MỚI** — hộp thoại liên kết máy (tách ra vì bản gộp 336 LOC vượt trần) |
| `services/ui-v2/src/pages/Devices.test.tsx` | 397 | ≤800 (test) | **MỚI** — 20 test |
| `services/ui-v2/src/App.tsx` | +3 | — | route `/devices` (đặt sau `/workforce/:workerId`) |
| `services/ui-v2/src/lib/nav.ts` | +7 | — | nav "Thiết bị" + import icon `Laptop` |
| `docs/techdebt/TECHDEBT.md` | +1 dòng | — | TD-0581 (flake có sẵn) |

Không chạm file nào của 1B (`Workforce*`, `workforceApi.ts`) hay 1C (`components/wizard`) —
đã kiểm bằng `git diff` trong worktree chung.

## 3. API shape — route nào trả gì (đọc từ code, không từ doc)

Nguồn: `services/api/routes_devices.py`, `_devices_shapes.py`, `routes_device_grants.py`.

| Route | Dùng ở 1A | Body / Response thật |
|---|---|---|
| `GET /devices` | ✅ `listDevices` | query `scope=mine\|tenant`, `user_sub`, `status`, `include_revoked`, `limit`(1–200, def 50), `cursor` → `{items: Device[], next_cursor: string\|null, has_more: bool}` |
| `GET /devices/{id}` | ❌ | `Device` (chưa cần: thẻ danh sách đã đủ field; không có màn chi tiết trong R-2) |
| `POST /devices/pairings` | ✅ `createPairing` | `{display_name(1..128), requested_caps?: string[]}` → **chỉ 3 field** `{pairing_id, deep_link, expires_at}` (token CHỈ nằm trong `deep_link`, DB giữ sha256) |
| `POST /devices/enroll` | ❌ **có chủ ý** | cần `pubkey_ed25519` + `proof` ký bằng khoá trong keychain máy ⇒ việc của Cowork host (`apps/cowork/src-tauri/src/device.rs`), Portal không làm được |
| `PATCH /devices/{id}` | ✅ `revokeDevice` (chỉ nhánh `status:"revoked"`) | `{status?: "revoked", display_name?, capabilities?, reason?}` → `Device` |
| `PUT /devices/{id}/grants` | ✅ `replaceGrants` | `{grants: [{root, mode:"read"\|"read_write", patterns?, max_bytes?}] (≤20), reason?}` → `{device_id, policy_version, grants, applies_on_reconnect}` |
| `POST /devices/jobs/{id}/retry` · `GET /devices/jobs/waiting` | ❌ | thuộc O-4 ("việc đang chờ tôi"), không phải R-2 — giữ phạm vi tối thiểu |

**Vocab đóng, FE khớp đúng từng chữ:**
- `status`: `pending\|active\|revoked\|expired` (`registry.STATUS_VALUES`) — giá trị lạ hiện nguyên văn, không im lặng bỏ.
- `capabilities`: `replay_web, record_web, file.read, file.write, screen, desktop_action` (`capabilities.CAPABILITY_VALUES`).
- `os_info`: `{os, ver, arch, app_version}` (`device.rs::OsInfo`) — `ver` thường là `"unknown"`, FE **bỏ** chứ không hiện chữ "unknown".
- `online`: **server tính** (`last_seen_at` < `PRESENCE_TTL_SECONDS` = 60s). FE không tự suy từ `last_seen_at`.

**Hình dáng lỗi (quan trọng — khác surface khác):** route `/devices` dùng `HTTPException`
nên qua `error_handlers.legacy_http_exception_handler` body là `{"detail": "<chuỗi VI>"}`,
**không** phải envelope canonical `{"detail":{code,detail}}`. `deviceErrorMessage()` bóc cả
hai dạng; có test cho 400 (đường dẫn tương đối), 409 (máy đã thu hồi), 403, 503.

## 4. Context7 / freshness (G3)

| Thư viện | Bản **cài thật** (`node_modules/*/package.json`) | Context7 verify | Kết luận |
|---|---|---|---|
| `@tanstack/react-query` | **5.102.8** | `/tanstack/query` @ v5.90.3 — §invalidations-from-mutations, §migrating-to-v5 | API object-signature duy nhất: `useQuery({queryKey, queryFn})`, `useMutation({mutationFn, onSuccess})`, `queryClient.invalidateQueries({queryKey})`. Code dùng đúng dạng này; không còn dạng positional của v4. |
| `react-router-dom` | **6.30.6** | `/websites/reactrouter_6_30_3` — §use-navigate, §use-params | `useNavigate(): NavigateFunction`, `<Route element>` khai báo — không deprecated. Màn này không cần `useNavigate` (không có điều hướng rời trang), nav qua `NAV_ITEMS` + `NavLink` của AppShell. |
| `react` / `vitest` / `typescript` / `@testing-library/react` | 19.3.0 / 3.2.7 / 5.9.3 / 16.3.3 | — | không API mới cần verify cho lát này |

## 5. Tuân thủ canonical path (rules §3.7)

- Dữ liệu **chỉ** qua `lib/devicesApi.ts` → `lib/http.ts` (`call`/`qs`, cookie + CSRF ở đó) + TanStack Query. `grep` xác nhận **0 raw `fetch(`** trong file mới.
- Màu **chỉ** semantic token (`bg-status-*`, `text-ink/muted`, `bg-card-2`, `border-line`). `grep` xác nhận **0 raw tailwind palette** (`bg-red-500`…).
- Overlay dùng `components/sessions/Modal.tsx` dùng chung (focus-trap Tab/Shift+Tab, Esc đóng, `aria-modal` + `aria-labelledby`) — **không** dựng modal thứ hai.
- Primitive UI dùng `components/ui.tsx` (`Button/Card/Badge/Field/TextInput/EmptyState/PageHeader/ErrorNote/Spinner`) — không rebuild component đã có.
- Lọc + phân trang chạy **ở server** (`status`/`include_revoked`/`scope`/`cursor` là query thật) — không lọc client trên trang đã cắt.
- a11y: mỗi máy là một `<section aria-labelledby>` (role `region` có tên) để trình đọc màn hình nhảy giữa các máy; mọi nút hành động có `aria-label` kèm tên máy ("Thu hồi máy Laptop công ty"); mọi input có `<label htmlFor>`; focus ring qua `focus-visible:ring-accent`.
- Nav: `{to:"/devices", label:"Thiết bị", icon:Laptop, capability:"devices.link"}`.

### Capability nào gác màn này

`devices.link` (`_device_permissions.py`) là **`open_to_all=True`** ⇒ mọi role đã đăng nhập đều
có, nên mục nav hiện với tất cả — đúng ý ADR-0066 §2 ("liên kết laptop của chính mình là tự
phục vụ, không phải quyền IT"). Khai capability trong `NAV_ITEMS` để mục tự ẩn nếu một ngày
quyền bị siết. `devices.manage` (IT, `admin_floor`) chỉ gác **một** thứ ở FE: ô "Xem máy của
cả đơn vị (IT)" (`scope=tenant`) — route trả **403 thẳng** chứ không âm thầm thu về "máy của
tôi", nên mời người không có quyền bấm vào đó là mời họ vào lỗi. Có test cho cả hai hướng.

## 6. Hai phát hiện ở ranh giới (đã xử lý, không để UI nói sai)

1. **`requested_caps: []` KHÔNG phải "không quyền gì"** — `normalise_capabilities` coi mảng
   rỗng (và `None`) là `DEFAULT_CAPABILITIES` = `record_web + replay_web`. Nếu UI im lặng,
   người bỏ chọn hết sẽ tin mình vừa tạo một máy không làm được gì, trong khi máy vẫn có hai
   quyền web. Hộp thoại giờ nói thẳng khi danh sách rỗng ("nền tảng áp mặc định: …"); có test.
2. **`cancelled_jobs` không travel ra client** — `revoke()` trả nó nhưng `device_view()` là
   whitelist theo `DEVICE_FIELDS` nên field bị cắt. Vì vậy UI **không** hứa "đã huỷ N việc";
   chỉ nói trước (trong hộp xác nhận) rằng việc đang chờ sẽ bị huỷ.

## 7. Gap / nợ để lại (đọc trước khi làm stage sau)

| # | Gap | Vì sao không đóng ở 1A |
|---|---|---|
| **G-1** | **Không có route ĐỌC danh sách thư mục đang cấp.** `PUT .../grants` là replace-toàn-bộ và `DEVICE_FIELDS` không mang `grants`. Hộp thoại mở ra **rỗng** và nói thẳng điều đó + "nhập đầy đủ mọi thư mục máy cần, để trống hết là thu lại tất cả"; sau khi lưu thì hiện danh sách vừa lưu + `policy_version`. | Đóng gap này = **mint endpoint backend mới** (`GET /devices/{id}/grants`), vượt phạm vi TO-1A ("DO NOT mint new backend endpoints"). **Cần quyết định của B.** Đây là gap UX thật: người dùng phải tự nhớ danh sách cũ, nếu nhớ thiếu là thu quyền ngoài ý muốn. |
| **G-2** | Không wire `PATCH` nhánh đổi tên / đổi `capabilities` của máy đã liên kết. | R-2 chỉ yêu cầu liên kết + grant + thu hồi; thêm vào là gold-plating (§4.1 mục 6). Backend đã sẵn nếu B muốn. |
| **G-3** | Không wire O-4 (`jobs/waiting`, `jobs/{id}/retry`). | Thuộc màn "Việc chờ tôi", không phải R-2. |
| **G-4** | Chưa có E2E Playwright cho `/devices` (chỉ vitest + jsdom). | Lane E2E là **Stage 4** theo spec (`TO-4`); `scripts/e2e-local.sh` + lane parity chạy ở đó qua ingress thật. |
| **TD-0581** | Flake `WorkflowRun.upload.test.tsx` (có sẵn, không do 1A). | Ngoài phạm vi; đã ledger. |

## 8. Scan bảo mật (G9) — CLEAN

Quét toàn bộ file mới + 2 file sửa bằng bộ pattern ở rules §9 (provider key, PEM, DB URL có
credential, JWT, generic assignment, AWS/GitHub/Google) ⇒ **không match**. `deep_link` trong
test là chuỗi giả `agentos-cowork://pair?token=abc` (fixture, không phải token thật). Không
file nào log/echo token; ô hiện deep link là `readOnly` và chỉ tồn tại trong phiên của hộp thoại.
