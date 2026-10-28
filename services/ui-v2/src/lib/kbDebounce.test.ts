import { afterEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useDebouncedCommit, useDebouncedValue } from "@/lib/kbDebounce";

afterEach(() => { vi.useRealTimers(); });

describe("useDebouncedValue", () => {
  it("returns the initial value at once, then only the last value after typing stops", () => {
    vi.useFakeTimers();
    const { result, rerender } = renderHook(({ v }) => useDebouncedValue(v, 300), { initialProps: { v: "a" } });
    expect(result.current).toBe("a");

    rerender({ v: "ab" });
    act(() => { vi.advanceTimersByTime(200); });
    rerender({ v: "abc" });
    act(() => { vi.advanceTimersByTime(299); });
    expect(result.current).toBe("a"); // vẫn đang gõ: timer bị đặt lại

    act(() => { vi.advanceTimersByTime(1); });
    expect(result.current).toBe("abc");
  });
});

describe("useDebouncedCommit", () => {
  it("commits with the LATEST filters: a filter changed while typing is not reverted", () => {
    vi.useFakeTimers();
    const applied: { q: string; status: string }[] = [];
    const { rerender } = renderHook(({ term, status }) => useDebouncedCommit(term, (q) => {
      applied.push({ q, status });
    }, 300), { initialProps: { term: "", status: "all" } });
    rerender({ term: "phep", status: "all" });
    act(() => { vi.advanceTimersByTime(100); });
    rerender({ term: "phep", status: "approved" }); // đổi bộ lọc khác trong lúc chờ
    act(() => { vi.advanceTimersByTime(300); });
    expect(applied.at(-1)).toEqual({ q: "phep", status: "approved" });
  });
});
