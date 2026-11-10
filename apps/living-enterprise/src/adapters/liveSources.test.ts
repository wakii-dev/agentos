import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getLocale, setLocale } from "@/i18n";
import { SseHttpError } from "./liveSse";
import {
  failureOf, issueOf, issueRows, issueText, retryDelayMs, retryTransient, sleep, useLiveSources,
} from "./liveSources";

const http = (status: number) => new SseHttpError(status, "x");
const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };

beforeEach(() => { useLiveSources.getState().reset(); });
afterEach(() => { vi.useRealTimers(); setLocale("vi"); });

describe("failureOf", () => {
  it.each<[string, unknown, string]>([
    ["401", http(401), "unauthorized"],
    ["403", http(403), "forbidden"],
    ["500", http(500), "transient"],
    ["502", http(502), "transient"],
    ["503", http(503), "transient"],
    ["408", http(408), "transient"],
    ["429", http(429), "transient"],
    ["404", http(404), "permanent"],
    ["400", http(400), "permanent"],
    ["fetch rejected (network)", new TypeError("Failed to fetch"), "transient"],
    ["body not JSON", new SyntaxError("Unexpected token <"), "permanent"],
    ["wrong shape", new Error("bad_payload"), "permanent"],
  ])("%s ⇒ %s", (_name, err, expected) => {
    expect(failureOf(err)).toBe(expected);
  });

  it("only a refusal is a permission issue; everything else that is not 401 is just unavailable", () => {
    expect(issueOf("forbidden")).toBe("forbidden");
    expect(issueOf("transient")).toBe("unavailable");
    expect(issueOf("permanent")).toBe("unavailable");
  });
});

describe("retryDelayMs", () => {
  it("doubles from 1 s up to the cap; jitter picks a point in the upper half", () => {
    expect([0, 1, 2, 3].map((a) => retryDelayMs(a, 60_000, () => 1))).toEqual([1_000, 2_000, 4_000, 8_000]);
    expect([0, 1, 2, 3].map((a) => retryDelayMs(a, 60_000, () => 0))).toEqual([500, 1_000, 2_000, 4_000]);
    expect(retryDelayMs(50, 15_000, () => 1)).toBe(15_000);
    expect(retryDelayMs(50, 15_000, () => 0)).toBe(7_500);
    expect(retryDelayMs(2, 60_000, () => 0.5)).toBe(3_000);
  });
});

describe("sleep", () => {
  it("waits, and an abort ends the wait at once", async () => {
    vi.useFakeTimers();
    const ac = new AbortController();
    let done = false;
    void sleep(5_000, ac.signal).then(() => { done = true; });
    vi.advanceTimersByTime(4_999);
    await flush();
    expect(done).toBe(false);
    ac.abort();
    await flush();
    expect(done).toBe(true);
    await sleep(5_000, ac.signal); // already aborted: resolves without a timer
  });
});

describe("retryTransient", () => {
  const opts = (over: Partial<Parameters<typeof retryTransient>[1]> = {}) => ({
    maxAttempts: 5, maxDelayMs: 60_000, signal: new AbortController().signal, jitter: () => 0, ...over,
  });

  it("retries a transient failure with backoff until it works", async () => {
    vi.useFakeTimers();
    const fn = vi.fn<() => Promise<string>>()
      .mockRejectedValueOnce(http(503))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValue("ok");
    const onRetry = vi.fn();
    const p = retryTransient(fn, opts({ onRetry }));
    await flush();
    expect(fn).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(500);
    await flush();
    expect(fn).toHaveBeenCalledTimes(2);
    vi.advanceTimersByTime(999);
    await flush();
    expect(fn).toHaveBeenCalledTimes(2);
    vi.advanceTimersByTime(1);
    await expect(p).resolves.toBe("ok");
    expect(onRetry).toHaveBeenCalledTimes(2);
  });

  it.each([401, 403, 404])("%i is thrown at once, never retried", async (status) => {
    const fn = vi.fn().mockRejectedValue(http(status));
    await expect(retryTransient(fn, opts())).rejects.toMatchObject({ status });
    expect(fn).toHaveBeenCalledTimes(1);
  });

  it("gives up after maxAttempts with the last error", async () => {
    vi.useFakeTimers();
    const fn = vi.fn().mockRejectedValue(http(500));
    const p = retryTransient(fn, opts({ maxAttempts: 3 }));
    const settled = p.catch((e: unknown) => e);
    for (let i = 0; i < 4; i++) { vi.advanceTimersByTime(60_000); await flush(); }
    expect(await settled).toMatchObject({ status: 500 });
    expect(fn).toHaveBeenCalledTimes(3);
  });

  it("stops when the session is aborted", async () => {
    vi.useFakeTimers();
    const ac = new AbortController();
    const fn = vi.fn().mockRejectedValue(http(503));
    const settled = retryTransient(fn, opts({ signal: ac.signal, maxAttempts: Infinity })).catch((e: unknown) => e);
    await flush();
    ac.abort();
    await flush();
    expect(await settled).toMatchObject({ status: 503 });
    expect(fn).toHaveBeenCalledTimes(1);
  });
});

describe("issues", () => {
  it("say what could not be seen, in both languages", () => {
    expect(issueText("summary", "forbidden")).toBe("Không có quyền xem chỉ số chi phí và giá trị");
    expect(issueText("stream", "forbidden")).toBe("Không có quyền xem luồng sự kiện trực tiếp");
    expect(issueText("runs", "unavailable")).toBe("Chưa đọc được lịch sử chạy");
    expect(issueText("workers", "partial")).toBe("Chỉ đọc được một phần danh sách nhân sự");
    setLocale("en");
    expect(getLocale()).toBe("en");
    expect(issueText("summary", "forbidden")).toBe("No permission to view cost and value metrics");
    expect(issueText("approvals", "forbidden")).toBe("No permission to view pending approvals");
  });

  it("are listed in the order of the sources, whatever order they were reported in", () => {
    const s = useLiveSources.getState();
    s.report("stream", "forbidden");
    s.report("summary", "forbidden");
    s.report("workers", "partial");
    expect(issueRows(useLiveSources.getState().issues).map((r) => r.source)).toEqual(["workers", "summary", "stream"]);
  });

  it("report(null) clears, an unchanged report does not make a new state, reset clears all", () => {
    const s = useLiveSources.getState();
    s.report("summary", "forbidden");
    const first = useLiveSources.getState().issues;
    s.report("summary", "forbidden");
    expect(useLiveSources.getState().issues).toBe(first);
    s.report("summary", null);
    expect(useLiveSources.getState().issues).toEqual({});
    s.report("summary", null);
    s.report("runs", "unavailable");
    s.reset();
    expect(useLiveSources.getState().issues).toEqual({});
  });
});
