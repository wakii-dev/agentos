import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FAILED_RUNS_KEY, FAILED_RUN_NOTE_MAX, failedRunsApi } from "@/lib/failedRunsApi";
import { BASE } from "@/lib/http";

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status < 400,
    status,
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
  // `http.call` đọc localStorage cho Accept-Language; jsdom của bản vitest hiện tại không cấp (TD-0336).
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

describe("failedRunsApi — đường dẫn & method khớp backend (không prefix /api trong route)", () => {
  it("list: GET /approvals/failed-runs", async () => {
    const rows = [{ id: 7, item_key: "TADS-1" }];
    fetchMock.mockResolvedValue(jsonResponse(rows));
    await expect(failedRunsApi.list()).resolves.toEqual(rows);
    const [url, init] = lastCall();
    expect(url).toBe(`${BASE}/approvals/failed-runs`);
    expect((init.method ?? "GET").toUpperCase()).toBe("GET");
  });

  it("detail: GET /approvals/failed-runs/{id}", async () => {
    await failedRunsApi.detail(42);
    expect(lastCall()[0]).toBe(`${BASE}/approvals/failed-runs/42`);
  });

  it("rerun: POST /approvals/failed-runs/{id}/rerun không thân", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ id: 42, status: "rerun_requested", rerun_run_id: "run_9" }, 202));
    await expect(failedRunsApi.rerun(42)).resolves.toEqual({ id: 42, status: "rerun_requested", rerun_run_id: "run_9" });
    const [url, init] = lastCall();
    expect(url).toBe(`${BASE}/approvals/failed-runs/42/rerun`);
    expect(init.method).toBe("POST");
    expect(init.body).toBeUndefined();
  });

  it("resolve: POST /approvals/failed-runs/{id}/resolve với {note}", async () => {
    await failedRunsApi.resolve(42, "Đã nhờ Monitor thêm PAT");
    const [url, init] = lastCall();
    expect(url).toBe(`${BASE}/approvals/failed-runs/42/resolve`);
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({ note: "Đã nhờ Monitor thêm PAT" });
  });
});

describe("failedRunsApi — hằng", () => {
  it("giới hạn ghi chú khớp backend (500) và khoá query dưới nhánh approvals", () => {
    expect(FAILED_RUN_NOTE_MAX).toBe(500);
    expect(FAILED_RUNS_KEY[0]).toBe("approvals");
  });
});
