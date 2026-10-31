/**
 * Biên của bộ dịch (spec ui-i18n-en R-2, review Pass 1):
 * - header `Accept-Language` của `http.call` và `sse.streamSse` đi theo `setLocale` ngay
 *   (backend `error_handlers._language` chỉ nhận `en*` / còn lại `vi`);
 * - chunk EN tải lỗi (mạng) ⇒ `setLocale` ném, giao diện ở lại `vi` (không trắng màn), không
 *   ghi lựa chọn hỏng vào storage; `initLocale` nuốt lỗi và vẫn để app vẽ bằng `vi`.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

function okJson(): Response {
  return {
    ok: true, status: 200, statusText: "OK",
    headers: { get: () => "application/json" },
    json: async () => ({}), text: async () => "{}",
  } as unknown as Response;
}

function okStream(): Response {
  const body = new ReadableStream<Uint8Array>({ start(c) { c.close(); } });
  return { ok: true, status: 200, statusText: "OK", body } as unknown as Response;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.doUnmock("@/i18n/enMessages");
  vi.resetModules();
});

describe("Accept-Language theo ngôn ngữ đang chọn", () => {
  it("http.call và streamSse gửi vi mặc định, en ngay sau setLocale('en')", async () => {
    const { setLocale } = await import("@/lib/i18n");
    const { call } = await import("@/lib/http");
    const { streamSse } = await import("@/lib/sse");
    const fetchMock = vi.fn(async (_url: string, init: RequestInit) => (
      (init.headers as Record<string, string>).Accept === "text/event-stream" ? okStream() : okJson()));
    vi.stubGlobal("fetch", fetchMock);
    const header = (i: number) => (fetchMock.mock.calls[i][1].headers as Record<string, string>)["Accept-Language"];

    await call("/x");
    await streamSse("/s", { onEvent: () => undefined });
    expect([header(0), header(1)]).toEqual(["vi", "vi"]);

    await setLocale("en");
    await call("/x");
    await streamSse("/s", { onEvent: () => undefined });
    expect([header(2), header(3)]).toEqual(["en", "en"]);
    await setLocale("vi");
  });
});

describe("chunk EN tải lỗi", () => {
  it("setLocale ném, ở lại vi, không ghi storage; initLocale không ném và để vi", async () => {
    vi.doMock("@/i18n/enMessages", () => {
      throw new Error("Failed to fetch dynamically imported module");
    });
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const i18n = await import("@/lib/i18n");
    localStorage.removeItem(i18n.LOCALE_KEY);

    await expect(i18n.setLocale("en")).rejects.toThrow();
    expect(i18n.currentLocale()).toBe("vi");
    expect(document.documentElement.lang).not.toBe("en");
    expect(localStorage.getItem(i18n.LOCALE_KEY)).toBeNull();

    localStorage.setItem(i18n.LOCALE_KEY, "en");
    await expect(i18n.initLocale()).resolves.toBeUndefined();
    expect(i18n.currentLocale()).toBe("vi");
    localStorage.removeItem(i18n.LOCALE_KEY);
  });
});
