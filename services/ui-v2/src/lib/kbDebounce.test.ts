import { afterEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useDebouncedValue } from "@/lib/kbDebounce";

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
