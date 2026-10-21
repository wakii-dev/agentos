import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BASE } from "@/lib/http";
import { faqActionLabel, faqStatusLabel, kbFaqApi } from "@/lib/kbFaqApi";

/** Response giả cho `http.call` (chỉ đọc ok/status/headers/json/text). */
function jsonResponse(body: unknown): Response {
  return {
    ok: true,
    status: 200,
    statusText: "OK",
    headers: { get: () => "application/json" },
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

let fetchMock: ReturnType<typeof vi.fn>;

function lastCall(): [string, RequestInit] {
  return fetchMock.mock.calls[fetchMock.mock.calls.length - 1] as unknown as [string, RequestInit];
}

beforeEach(() => {
  fetchMock = vi.fn(async () => jsonResponse({}));
  vi.stubGlobal("fetch", fetchMock);
  const store = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
    clear: () => store.clear(),
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("kbFaqApi — R-32 xoá mềm dùng route mutation có sẵn, KHÔNG @router.delete", () => {
  it("deleteFaq POST /kb/faq/{id}/delete với reason", async () => {
    await kbFaqApi.deleteFaq(12);
    const [url, init] = lastCall();
    expect(url).toBe(`${BASE}/kb/faq/12/delete`);
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({ reason: "" });
    // Là POST (không phải DELETE) — R-32: 0 @router.delete, xoá là một verdict.
    expect(init.method).not.toBe("DELETE");
  });

  it("listFaq truyền đúng `q` (một ô tìm, backend khớp cả mã lẫn chữ — R-25)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ faq: [], actions: [], statuses: [] }));
    await kbFaqApi.listFaq({ q: "4123" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/faq?q=4123`);
    // Không có tham số `?id=` và không có route /kb/faq/search.
    expect(lastCall()[0]).not.toContain("id=");
    expect(lastCall()[0]).not.toContain("/search");
  });
});

describe("kbFaqApi — nhãn từ vựng của server", () => {
  it("nhãn trạng thái `deleted` = Đã xoá", () => {
    expect(faqStatusLabel("deleted")).toBe("Đã xoá");
  });

  it("nhãn thao tác ánh xạ mã → tiếng Việt; mã lạ hiện nguyên trạng", () => {
    expect(faqActionLabel("delete")).toBe("Xoá");
    expect(faqActionLabel("approve")).toBe("Duyệt");
    expect(faqActionLabel("retract")).toBe("Gỡ");
    expect(faqActionLabel("some_new_action")).toBe("some_new_action");
  });
});
