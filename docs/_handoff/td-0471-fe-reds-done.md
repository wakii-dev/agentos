# TD-0471 — 33 test vitest đỏ sẵn ở `services/ui-v2` — DONE

> Phiên: 2026-10-18 · WORKDIR `services/ui-v2` · KHÔNG commit / push / deploy.
> Kết quả: **33 failed → 0 failed**. Trước: `Test Files 6 failed | 47 passed (53)` · `Tests 33 failed | 456 passed (489)`.
> Sau: `Test Files 54 passed (54)` · `Tests 491 passed (491)` (54/491 = 53/489 cũ + 1 file guard mới 2 ca).

## 1. Kết luận một câu

Cả 33 ca đỏ là **một lỗi môi trường test duy nhất**, không phải lỗi hợp đồng và không phải lỗi code sản phẩm:
`populateGlobal` của vitest thay `AbortController`/`AbortSignal` bằng **bản của jsdom** nhưng để `Request` nguyên là
**undici built-in của Node**, còn `localStorage`/`sessionStorage` thì **không** được đổ từ jsdom lên global trên Node ≥ 24.
Sửa **một lần ở tầng environment** (`vite.config.ts` → `src/test/jsdomNodeWeb.ts`); **không sửa test, không sửa code sản phẩm,
không skip/xfail, không nới assertion**.

## 2. Bảng: file | nhóm nguyên nhân | sửa phía nào | bằng chứng

| File | Số ca đỏ | Nhóm nguyên nhân | Sửa phía nào | Bằng chứng |
|---|---|---|---|---|
| `src/lib/authToken.test.ts` | 10 | **A — Storage** | môi trường test | `TypeError: Cannot read properties of undefined (reading 'setItem')` tại `authToken.test.ts:57`; `afterEach` `localStorage.clear()` tại `:50` làm đỏ cả 10 ca |
| `src/pages/Login.test.tsx` | 11 | **A** (+ **B** kéo theo) | môi trường test | `… (reading 'clear')` tại `Login.test.tsx:57`; `cleanup()` của RTL không chạy ⇒ `Found multiple elements with the role "button" and name "Đăng nhập"`; thêm `Unhandled Rejection: RequestInit: Expected signal …` từ `react-router/lib/hooks.tsx:1106` |
| `src/lib/apiAuth.test.ts` | 1 | **A** | môi trường test | `… (reading 'getItem')` tại `apiAuth.test.ts:120` (`expect(localStorage.getItem("agentos-v2.user")).toBeNull()`) |
| `src/pages/TeamCreate.routing.test.tsx` | 7 | **B — AbortSignal lệch realm** | môi trường test | 1 ca ném trực tiếp `TypeError: RequestInit: Expected signal ("AbortSignal {}") to be an instance of AbortSignal` ❯ `createClientSideRequest` ❯ `startNavigation` tại `TeamCreate.routing.test.tsx:160`; 5 ca `findByText` timeout vì navigation ném nên DOM không đổi; 1 ca `expected '/workflows/drafts' to be '/workflows/new'` (cùng gốc: `navigate()` ném ⇒ location không đổi) |
| `src/components/wizard/Step5Activated.flow.test.tsx` | 2 | **B** | môi trường test | `Unable to find an element with the text: workflow-detail:wf-created-42` + `Unhandled Rejection … AbortSignal` cùng stack `createClientSideRequest` |
| `src/pages/WorkflowRun.upload.test.tsx` | 2 | **B** | môi trường test | `Unable to find an element with the text: Run started` + cùng stack `createClientSideRequest` |
| **Tổng** | **33** | A = 22 · B = 11 | **1 fix, tầng environment** | — |

## 3. Root cause theo tầng (§13.3 bước 3)

Đo trực tiếp trong môi trường test (probe tạm, đã xoá) và so với Node chạy trần:

| Phép đo | Trong jsdom env (trước fix) | Node trần |
|---|---|---|
| `String(globalThis.AbortSignal)` | `class AbortSignal extends globalObject.EventTarget` ⇒ **của jsdom** | `class AbortSignal extends EventTarget` ⇒ native |
| `util.inspect(new AbortController().signal)` | `AbortSignal {}` | `AbortSignal { aborted: false }` |
| `new Request(url, { signal })` | **TypeError** (kể cả signal lấy ra từ chính một `Request`) | `OK` |
| `typeof localStorage` | `undefined` + `ExperimentalWarning: localStorage is not available because --localstorage-file was not provided` | n/a |

Vì sao thiết kế hiện tại cho phép lỗi — đọc `node_modules/vitest/dist/chunks/index.CmSc2RE5.js`:

```js
function getWindowKeys(global, win, additionalKeys = []) {
  const keysArray = [...additionalKeys, ...KEYS];
  … .filter((k) => {
    if (skipKeys.includes(k)) return false;
    if (k in global) return keysArray.includes(k);   // key đã có trên global Node
    return true;
  })
```

- `AbortController`, `AbortSignal` **∈ `KEYS`** ⇒ bị ghi đè bằng bản jsdom. `Request`/`Response`/`fetch` **∉ `KEYS`** và jsdom
  không hiện thực ⇒ giữ undici của Node. undici brand-check signal bằng `instanceof` lớp native của nó ⇒ **mọi** signal do
  jsdom tạo bị từ chối. Trong trình duyệt thật `Request` và `AbortSignal` cùng realm; ở đây lệch realm. Hệ quả: **mọi lần
  điều hướng của data-router** (`createMemoryRouter` / `createBrowserRouter`) ném.
- `localStorage`, `sessionStorage` **∉ `KEYS`**, nhưng Node ≥ 24 đã tự định nghĩa sẵn hai global đó ⇒ `k in global` đúng ⇒
  vitest **không** đổ Storage của jsdom lên global, và bản của Node trả `undefined` khi thiếu `--localstorage-file`.
- Vì sao không sửa được trong `setupFiles`: setup file chạy **sau** khi global đã bị thay, lúc đó không còn tham chiếu nào
  tới lớp native để trả lại. Phải bọc environment (chụp trước setup, vá sau setup).

## 4. Fix (3 file, tất cả trong `services/ui-v2/**`)

| File | Trạng thái | Nội dung |
|---|---|---|
| `src/test/jsdomNodeWeb.ts` | **mới** (69 LOC) | Custom vitest environment bọc `builtinEnvironments.jsdom`: (1) chụp `AbortController`/`AbortSignal` **native** ở module scope — lúc này global còn nguyên bản Node — rồi gán lại sau `jsdom.setup()` (accessor của `populateGlobal` có setter nên gán thẳng là thắng); (2) `delete global.localStorage` + `sessionStorage` **trước** `jsdom.setup()` để `k in global` thành false và Storage **thật của jsdom** được đổ lên. Có comment giải thích đầy đủ + trỏ nợ TD-0352/TD-0379/TD-0471. |
| `vite.config.ts` | sửa 1 dòng | `environment: "jsdom"` → `environment: "./src/test/jsdomNodeWeb.ts"` (vitest resolve theo file khi tên bắt đầu bằng `.` hoặc `/` — `vitest/dist/worker.js:42`). |
| `src/test/environment.test.ts` | **mới** (35 LOC) | Guard 2 ca ghim đúng 2 bất biến, để lần sau vỡ là **1 ca có tên rõ ràng** thay vì 33 ca rải rác. |

**KHÔNG sửa**: bất kỳ file test nào trong 6 file đỏ, bất kỳ file code sản phẩm nào, `src/test/setup.ts`, `docs/**`.

## 5. Hai giả thiết trong TD-0471 — đã kiểm, đều KHÔNG đúng

1. *"`apiAuth.test.ts` + `authToken.test.ts` còn theo hợp đồng auth cũ"* → **sai**. Hai file này **đã** ghim đúng hợp đồng
   ADR-0068: `csrfToken()`/`hasSessionHint()` đọc cookie CSRF, `api.login` "response KHÔNG có token", cộng **cổng grep trên
   source** chặn ghi token vào storage và chặn header `Authorization` ở FE. Chúng đỏ **chỉ vì** `localStorage` là `undefined`
   trong harness. Không có dòng test nào phải cập nhật theo hợp đồng.
2. *"`TeamCreate.routing` có thể ghim bảng route không tồn tại"* → **sai**. Bảng route trong test
   (`/workflows/drafts`, `/workflows/new`, `/workflows/new/:sessionId`, `/workflows/:id/detail`) khớp `App.tsx:76–79`.
   Không viết lại. Nhánh code chết của `TeamCreate.tsx` **giữ nguyên** (chờ B, OQ-7).
   *Ghi nhận P3 không sửa (tránh drift):* 2 **tên test** còn chữ `/teams` ("hiển thị danh sách tại /teams", "'Về danh sách'
   từ wizard → quay lại /teams") trong khi assertion dùng `/workflows/*`. Không sai hành vi (`/teams` vẫn tồn tại ở
   `App.tsx:81` như redirect → `/workflows/new`), chỉ là tên cũ.

## 6. Bằng chứng cổng

```
# Trước fix (Node 26)
Test Files  6 failed | 47 passed (53)
     Tests  33 failed | 456 passed (489)        Errors 11 errors

# Sau fix
$ cd services/ui-v2 && npx vitest run
Test Files  54 passed (54)
     Tests  491 passed (491)

# Fix có hiệu lực thật — trả `environment` về "jsdom" ⇒ guard đỏ đúng 2 triệu chứng gốc
× AbortSignal cùng realm với Request … → expected [Function] to not throw an error but
  'TypeError: RequestInit: Expected sign…' was thrown
× localStorage/sessionStorage là Storage dùng được … → expected undefined to be defined

# Version-robust (quyết định TD-0379: cổng FE chạy trên Node 20 khớp CI `node:20`)
Node 20.20.2 → Test Files 53 passed (53) | Tests 489 passed (489)   # lần chạy trước khi thêm guard
Node 24.15.0 → Test Files 53 passed (53) | Tests 489 passed (489)
Node 26.0.0  → Test Files 54 passed (54) | Tests 491 passed (491)

$ npm run check:fe      # lint + tsc --noEmit + tsc -p tsconfig.e2e.json
(exit 0, không cảnh báo)

# §6.2 kích thước: không .tsx sản phẩm nào > 300 LOC
$ find services/ui-v2/src -name "*.tsx" | xargs wc -l | awk '$1>300'
793 services/ui-v2/src/pages/KbChat.test.tsx     # file TEST, budget 800 ⇒ trong ngưỡng
# file mới: jsdomNodeWeb.ts 69 LOC · environment.test.ts 35 LOC
```

## 7. Drift check (§13.4)

`git status --porcelain` — chỉ 3 đường dẫn thuộc phiên này, đều trong `services/ui-v2/**`:

```
 M services/ui-v2/vite.config.ts
?? services/ui-v2/src/test/environment.test.ts
?? services/ui-v2/src/test/jsdomNodeWeb.ts
```

Các thay đổi `docs/architecture/**` trong working tree là **có sẵn trước phiên này** (mtime `Oct 17 21:04`, phiên khác),
không phải của việc này — không chạm tới.

## 8. Việc còn lại cho B

1. **Ledger** (`docs/techdebt/TECHDEBT.md` — không sửa vì phiên này cấm sửa `docs/**` ngoài file handoff này):
   `TD-0471` → `Done (fix môi trường test: services/ui-v2/src/test/jsdomNodeWeb.ts + vite.config.ts; 33→0 đỏ; guard src/test/environment.test.ts)`.
   Cùng gốc, nên đóng kèm: **TD-0352**, **TD-0379** (nay không cần "chỉ chạy trên Node 20" nữa — xanh trên 20/24/26),
   **TD-h** trong `docs/_handoff/v3-stage2-review-teach-fe.md`.
2. **TD-0472** (lane e2e `--project=kb` đọc token từ `localStorage`) là lớp **khác**: hợp đồng auth thật, không phải môi
   trường test — vẫn Open, không đụng trong phiên này.
3. **Giới hạn đã biết** của environment mới: chưa hiện thực `setupVM`, nên nếu sau này bật `pool: "vmThreads"` thì phải bổ
   sung (repo hiện không cấu hình `pool`). Ghi ở đây để không phát hiện lại bằng một lần đỏ.
