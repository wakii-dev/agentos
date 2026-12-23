/**
 * Môi trường test = jsdom **có các web primitive của Node còn nguyên**.
 *
 * Vì sao cần một environment riêng thay vì `environment: "jsdom"`:
 * `populateGlobal` của vitest (`vitest/dist/chunks/index.*.js::getWindowKeys`)
 * quyết định key nào của `window` được đổ lên global theo luật
 * `if (k in global) return KEYS.includes(k)`. Trên Node ≥ 24 luật đó sinh ra
 * HAI lỗ, cả hai chỉ sửa được **trước/sau** lúc env chạy — nên phải bọc, không
 * sửa được trong `setupFiles` (setup file chạy SAU khi global đã bị thay).
 *
 *   1. `AbortController`/`AbortSignal` nằm trong `KEYS` ⇒ bị thay bằng **bản
 *      của jsdom** (`class AbortSignal extends globalObject.EventTarget`),
 *      trong khi `Request`/`Response`/`fetch` KHÔNG nằm trong `KEYS` và jsdom
 *      không hiện thực chúng ⇒ vẫn là **undici built-in của Node**. undici
 *      brand-check signal bằng `instanceof` lớp `AbortSignal` native của nó,
 *      nên mọi signal do jsdom tạo đều bị từ chối:
 *      `TypeError: RequestInit: Expected signal ("AbortSignal {}") to be an
 *      instance of AbortSignal` — ném ngay trong `createClientSideRequest`
 *      (`@remix-run/router`), tức **mọi lần điều hướng của data-router**
 *      (`createMemoryRouter`/`createBrowserRouter`) đều nổ. Trong trình duyệt
 *      thật `Request` và `AbortSignal` cùng một realm; ở đây chúng lệch realm.
 *      ⇒ Trả `AbortController`/`AbortSignal` **native của Node** về global sau
 *      khi jsdom setup xong, cho khớp realm của `Request`.
 *
 *   2. `localStorage`/`sessionStorage` KHÔNG nằm trong `KEYS`, mà Node ≥ 24 lại
 *      tự định nghĩa sẵn hai global đó (Web Storage, cần `--localstorage-file`
 *      mới dùng được) ⇒ `k in global` đúng ⇒ vitest **không** đổ Storage của
 *      jsdom lên global, và cái của Node trả `undefined`
 *      (`ExperimentalWarning: localStorage is not available…`) ⇒ test chạm
 *      storage ném `Cannot read properties of undefined (reading 'setItem')`.
 *      ⇒ Xoá hai global của Node **trước** khi jsdom setup, để `k in global`
 *      thành false và Storage **thật của jsdom** được đổ lên.
 *
 * Không mock, không nới assertion: chỉ dựng lại đúng bộ global mà một trình
 * duyệt cung cấp. Nguồn gốc nợ: TD-0352 / TD-0379 / TD-0471 (và TD-h trong
 * `docs/_handoff/v3-stage2-review-teach-fe.md`).
 */
import { builtinEnvironments, type Environment } from "vitest/environments";

// Chụp TRƯỚC khi jsdom setup chạy: ở thời điểm module này được import, global
// vẫn là global Node nguyên bản (worker import environment rồi mới gọi setup).
const nodeAbortController = globalThis.AbortController;
const nodeAbortSignal = globalThis.AbortSignal;

/** Global mà Node ≥ 24 chiếm sẵn và chặn jsdom Storage đổ lên. */
const SHADOWED_STORAGE_KEYS = ["localStorage", "sessionStorage"] as const;

const jsdomNodeWeb: Environment = {
  name: "jsdom-node-web",
  transformMode: "web",
  async setup(global, options) {
    for (const key of SHADOWED_STORAGE_KEYS) {
      // `configurable: true` (đã kiểm bằng getOwnPropertyDescriptor), nên xoá
      // được. Idempotent: worker chạy nhiều file test, lần sau key đã biến mất.
      if (key in global) delete global[key];
    }

    const { teardown } = await builtinEnvironments.jsdom.setup(global, options);

    // `populateGlobal` cài accessor có setter (ghi vào `overrideObject`), nên
    // gán thẳng là thắng; teardown của jsdom vẫn trả global về nguyên trạng.
    global.AbortController = nodeAbortController;
    global.AbortSignal = nodeAbortSignal;

    return { teardown };
  },
};

export default jsdomNodeWeb;
