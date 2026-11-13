/**
 * The slow-machine hint offers Smooth mode once, only after the office has been slow for a while on
 * "auto" (owner 2026-11-08). The decision is pure (watchSlow); the card only offers.
 */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useStore } from "@/engine/store";
import { SLOW_FOR_MS, SLOW_FPS, SMOOTH_HINT_KEY, SmoothHint, watchSlow, type SlowWatch } from "./SmoothHint";

describe("watchSlow", () => {
  const run = (samples: number[]) => {
    let w: SlowWatch = { since: null };
    let slow = false;
    samples.forEach((fps, i) => { const r = watchSlow(w, fps, (i + 1) * 1000); w = r.watch; slow = slow || r.slow; });
    return slow;
  };
  it("raises only after SLOW_FOR_MS of samples under SLOW_FPS in a row", () => {
    const n = SLOW_FOR_MS / 1000;
    expect(run(Array(n).fill(SLOW_FPS - 10))).toBe(true);
    expect(run(Array(n - 1).fill(SLOW_FPS - 10))).toBe(false);
    // A good second resets the count: a short stall (a floor being built) never raises it.
    expect(run([...Array(n - 1).fill(20), 60, ...Array(n - 1).fill(20)])).toBe(false);
    expect(run(Array(30).fill(SLOW_FPS))).toBe(false);
  });
});

describe("SmoothHint", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); sessionStorage.removeItem(SMOOTH_HINT_KEY); useStore.setState({ quality: "auto", intro: "pending" }); });

  /** A hand-driven animation-frame clock: `frames(fps, ms)` runs the queued callbacks at that frame rate. */
  let now = 0;
  let queue: FrameRequestCallback[] = [];
  function clock() {
    now = 0;
    queue = [];
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => { queue.push(cb); return queue.length; });
    vi.stubGlobal("cancelAnimationFrame", () => { queue = []; });
    vi.spyOn(performance, "now").mockImplementation(() => now);
  }
  function frames(fps: number, ms: number) {
    for (let t = 0; t < ms; t += 1000 / fps) {
      now += 1000 / fps;
      const run = queue;
      queue = [];
      act(() => { for (const cb of run) cb(now); });
    }
  }

  it("on a slow machine offers Smooth once; taking it sets the quality; never again this session", () => {
    clock();
    useStore.setState({ quality: "auto", intro: "done" });
    render(<SmoothHint />);
    frames(20, SLOW_FOR_MS + 1500);
    fireEvent.click(screen.getByTestId("smooth-hint-on"));
    expect(useStore.getState().quality).toBe("smooth");
    expect(screen.queryByTestId("smooth-hint")).toBeNull();
    cleanup();
    useStore.setState({ quality: "auto" });
    render(<SmoothHint />);
    frames(20, SLOW_FOR_MS + 1500);
    expect(screen.queryByTestId("smooth-hint")).toBeNull();
  });

  it("stays quiet on a machine that keeps up, and on any quality other than auto", () => {
    clock();
    useStore.setState({ quality: "auto", intro: "done" });
    render(<SmoothHint />);
    frames(60, SLOW_FOR_MS + 1500);
    expect(screen.queryByTestId("smooth-hint")).toBeNull();
    cleanup();
    useStore.setState({ quality: "high" });
    render(<SmoothHint />);
    frames(20, SLOW_FOR_MS + 1500);
    expect(screen.queryByTestId("smooth-hint")).toBeNull();
  });
});
