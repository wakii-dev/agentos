import { afterEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";

/** A fresh gate (it is module state, open for the rest of the page once opened) and a fresh store each time. */
async function load() {
  vi.resetModules();
  const store = await import("@/engine/store");
  const gate = await import("./figureGate");
  return { useStore: store.useStore, ...gate };
}

afterEach(() => vi.resetModules());

describe("the office's people are built once the intro's first picture is on screen (first frame under 1 s)", () => {
  it("stays shut while the intro is about to play, and opens when CinematicIntro has drawn the tower", async () => {
    const { useStore, useFigureGate, openFigureGate } = await load();
    act(() => useStore.getState().setIntro("pending"));
    const { result } = renderHook(() => useFigureGate());
    expect(result.current).toBe(false);
    act(() => useStore.getState().setIntro("playing"));
    expect(result.current).toBe(false);
    act(() => openFigureGate());
    expect(result.current).toBe(true);
    // Open for the page: a Replay does not take the people away to build them again.
    act(() => useStore.getState().setIntro("pending"));
    expect(result.current).toBe(true);
  });

  it("opens when the intro ends without a first picture (skipped, reduced motion), and is open with no intro at all", async () => {
    const { useStore, useFigureGate } = await load();
    act(() => useStore.getState().setIntro("playing"));
    const { result } = renderHook(() => useFigureGate());
    expect(result.current).toBe(false);
    act(() => useStore.getState().setIntro("done"));
    expect(result.current).toBe(true);
    const again = await load();
    act(() => again.useStore.getState().setIntro("done"));
    expect(renderHook(() => again.useFigureGate()).result.current).toBe(true);
  });
});

describe("the intro's warm-up waits for every stand-in to become its rigged figure", () => {
  it("counts the people standing in, never below none, and the scene is not settled while any is", async () => {
    const { figurePending, figuresPending } = await load();
    const THREE = await import("three");
    const { newSettle, settled, SETTLE_FRAMES } = await import("./intro/warmup");
    const scene = new THREE.Scene();
    figurePending(1);
    figurePending(1);
    expect(figuresPending()).toBe(2);
    const st = newSettle();
    for (let i = 0; i < SETTLE_FRAMES + 5; i++) expect(settled(st, scene, i)).toBe(false);
    figurePending(-1);
    figurePending(-1);
    figurePending(-1);
    expect(figuresPending()).toBe(0);
    let done = false;
    for (let i = 0; i < SETTLE_FRAMES + 2 && !done; i++) done = settled(st, scene, 100 + i);
    expect(done).toBe(true);
  });
});
