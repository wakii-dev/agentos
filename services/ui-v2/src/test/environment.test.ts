/**
 * Cổng cho môi trường test (`src/test/jsdomNodeWeb.ts`).
 *
 * Hai bất biến dưới đây từng vỡ và làm **33 ca ở 6 file** đỏ cùng lúc
 * (TD-0352 / TD-0379 / TD-0471) với thông báo không nói lên nguyên nhân:
 * `RequestInit: Expected signal … AbortSignal` ném từ `@remix-run/router`, và
 * `Cannot read properties of undefined (reading 'setItem')`. Ghim chúng ở đây
 * để lần sau vỡ là vỡ **một ca, có tên rõ ràng**, thay vì 33 ca rải rác.
 *
 * Trả `environment` về `"jsdom"` ⇒ cả hai ca này đỏ (đã kiểm).
 */
import { describe, expect, it } from "vitest";

describe("môi trường test: jsdom + web primitive native của Node", () => {
  it("AbortSignal cùng realm với Request — data-router điều hướng được", () => {
    // `createMemoryRouter`/`createBrowserRouter` gọi đúng phép này ở mỗi lần
    // navigate (`@remix-run/router::createClientSideRequest`). jsdom thay
    // AbortController của Node trong khi Request vẫn là undici built-in ⇒
    // lệch realm ⇒ mọi navigation ném TypeError.
    const controller = new AbortController();

    expect(() => new Request("http://localhost/x", { signal: controller.signal })).not.toThrow();
  });

  it("localStorage/sessionStorage là Storage dùng được (Node ≥ 24 che bản của jsdom)", () => {
    for (const storage of [localStorage, sessionStorage]) {
      expect(storage).toBeDefined();
      storage.setItem("probe", "value");
      expect(storage.getItem("probe")).toBe("value");
      expect(storage.length).toBeGreaterThan(0);
      storage.clear();
      expect(storage.getItem("probe")).toBeNull();
    }
  });
});
