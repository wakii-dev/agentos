import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BASE } from "@/lib/http";
import { CHAT_SWITCH_LOG_PAGE_SIZE, kbChatSwitchApi } from "@/lib/kbChatSwitchApi";
import { faqErrorCode, faqErrorMessage, staleVersionOf } from "@/lib/kbFaqApi";

/** Response giả cho `http.call` (chỉ đọc ok/status/headers/json/text). */
function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status < 400,
    status,
    statusText: status < 400 ? "OK" : "Conflict",
    headers: { get: () => "application/json" },
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

let fetchMock: ReturnType<typeof vi.fn>;

function lastCall(): [string, RequestInit] {
  return fetchMock.mock.calls[fetchMock.mock.calls.length - 1] as unknown as [string, RequestInit];
}

const jsonBody = (): unknown => JSON.parse(String(lastCall()[1].body));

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

const STATE = {
  state: "off", message: "Tím đang tạm nghỉ.", contact: "hr@example.test", reason: "bảo trì",
  changed_by: "admin.a", changed_at: "2026-10-28T08:00:00+07:00", row_version: 3, seeded: true,
};

describe("kbChatSwitchApi — công tắc tạm dừng chatbot (R-40)", () => {
  it("getSwitch GET /kb/chat-switch (không prefix /api ở backend, BASE do http thêm)", async () => {
    fetchMock.mockResolvedValue(jsonResponse(STATE));
    const out = await kbChatSwitchApi.getSwitch();
    expect(lastCall()[0]).toBe(`${BASE}/kb/chat-switch`);
    expect(out.state).toBe("off");
    expect(out.row_version).toBe(3);
  });

  it("getNotice GET /kb/chat-switch/notice ⇒ {state, message, contact}", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ state: "off", message: "m", contact: "c" }));
    const out = await kbChatSwitchApi.getNotice();
    expect(lastCall()[0]).toBe(`${BASE}/kb/chat-switch/notice`);
    expect(out).toEqual({ state: "off", message: "m", contact: "c" });
  });

  it("turnOff POST …/off {reason, confirm, row_version}", async () => {
    fetchMock.mockResolvedValue(jsonResponse(STATE));
    await kbChatSwitchApi.turnOff({ reason: "bảo trì", confirm: true, row_version: 2 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/chat-switch/off`);
    expect(lastCall()[1].method).toBe("POST");
    expect(jsonBody()).toEqual({ reason: "bảo trì", confirm: true, row_version: 2 });
  });

  it("turnOn POST …/on {note, row_version}; row_version 0 = đơn vị chưa có công tắc", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ ...STATE, state: "on", reason: null }));
    const out = await kbChatSwitchApi.turnOn({ note: null, row_version: 0 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/chat-switch/on`);
    expect(jsonBody()).toEqual({ note: null, row_version: 0 });
    expect(out.state).toBe("on");
  });

  it("putMessage PUT …/message {message, contact, row_version}", async () => {
    fetchMock.mockResolvedValue(jsonResponse(STATE));
    await kbChatSwitchApi.putMessage({ message: "Tạm nghỉ", contact: "", row_version: 3 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/chat-switch/message`);
    expect(lastCall()[1].method).toBe("PUT");
    expect(jsonBody()).toEqual({ message: "Tạm nghỉ", contact: "", row_version: 3 });
  });

  it("listLog: trang đầu gửi limit mặc định, trang sau gửi cursor", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ entries: [], next_cursor: null, has_more: false }));
    await kbChatSwitchApi.listLog();
    expect(lastCall()[0]).toBe(`${BASE}/kb/chat-switch/log?limit=${CHAT_SWITCH_LOG_PAGE_SIZE}`);
    await kbChatSwitchApi.listLog({ cursor: "abc", limit: 20 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/chat-switch/log?limit=20&cursor=abc`);
  });

  it("409 STALE_VERSION đọc qua staleVersionOf (cùng phong bì {detail:{…}})", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ detail: {
      error: "STALE_VERSION", code: "STALE_VERSION", edited_by: "admin.b",
      updated_at: "2026-10-28T08:00:00+07:00", current_row_version: 4, message_vi: "Đã được admin.b xử lý.",
    } }, 409));
    const err = await kbChatSwitchApi.turnOff({ reason: "x", confirm: true, row_version: 3 })
      .catch((e: unknown) => e);
    expect(staleVersionOf(err)?.edited_by).toBe("admin.b");
  });

  it("409 INVALID_TRANSITION / SWITCH_NOT_INITIALISED có câu tiếng Việt kể cả khi thiếu message_vi", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ detail: { error: "SWITCH_NOT_INITIALISED", state: "off" } }, 409));
    const err = await kbChatSwitchApi.putMessage({ message: "m", contact: "", row_version: 0 })
      .catch((e: unknown) => e);
    expect(faqErrorCode(err)).toBe("SWITCH_NOT_INITIALISED");
    expect(faqErrorMessage(err)).not.toBe("Không thực hiện được.");
  });
});
