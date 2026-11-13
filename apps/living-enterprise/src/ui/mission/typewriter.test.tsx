/**
 * The show's typewriter runs on wall-clock time (stage 6A, command.spec "Presentation act 3"): it
 * used to add one character per interval tick, so a renderer that delivered a tick once a second
 * turned a 3 s prompt into minutes. Now each tick shows what the elapsed time is worth.
 */
import { renderHook } from "@testing-library/react";
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TYPEWRITER_CPS, typedLength, useTypewriter } from "./CommandComposer";

const TEXT = "Kiểm tra đơn hàng lỗi thanh toán hôm nay và báo cáo cho tôi";

describe("typedLength", () => {
  it("is elapsed × rate, capped at the text", () => {
    expect(typedLength(0, 10)).toBe(0);
    expect(typedLength(1000, 100)).toBe(TYPEWRITER_CPS);
    expect(typedLength(60_000, 10)).toBe(10);
    expect(typedLength(-5, 10)).toBe(0);
  });
});

describe("useTypewriter", () => {
  beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date("2026-11-07T09:00:00Z")); });
  afterEach(() => { vi.useRealTimers(); });

  it("types by elapsed time: one late tick catches up instead of adding one character", () => {
    const seen: string[] = [];
    renderHook(() => useTypewriter(TEXT, 1, true, (s) => seen.push(s)));
    expect(seen).toEqual([""]);
    // A busy main thread: two seconds pass and only one tick gets to run.
    act(() => {
      vi.setSystemTime(Date.now() + 2000);
      vi.advanceTimersByTime(1000 / TYPEWRITER_CPS);
    });
    const atLeast = Math.min(TEXT.length, Math.floor((2000 * TYPEWRITER_CPS) / 1000));
    expect(seen.at(-1)!.length).toBeGreaterThanOrEqual(atLeast);
    expect(TEXT.startsWith(seen.at(-1)!)).toBe(true);
  });

  it("finishes in length / rate seconds of steady ticks and then stops", () => {
    const seen: string[] = [];
    renderHook(() => useTypewriter(TEXT, 1, true, (s) => seen.push(s)));
    act(() => { vi.advanceTimersByTime(Math.ceil((TEXT.length / TYPEWRITER_CPS) * 1000) + 100); });
    expect(seen.at(-1)).toBe(TEXT);
    const n = seen.length;
    act(() => { vi.advanceTimersByTime(5000); });
    expect(seen.length).toBe(n);
  });

  it("shows the whole draft at once when not animated", () => {
    const seen: string[] = [];
    renderHook(() => useTypewriter(TEXT, 1, false, (s) => seen.push(s)));
    expect(seen).toEqual([TEXT]);
  });
});
