/**
 * Walk input's cleanup (P3): it let go of the pointer lock after removing its pointerlockchange listener, so the walk
 * store was never told and kept "pointer locked" (the overlay's "Esc to release the mouse") after the rig unmounted.
 */
import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { useWalk } from "@/engine/walkStore";
import { useWalkInput } from "./useWalkInput";

const initial = useWalk.getState();
afterEach(() => useWalk.setState(initial, true));

describe("useWalkInput cleanup", () => {
  it("unmounted while the mouse is locked: the lock is released and the store says so", () => {
    const canvas = document.createElement("canvas");
    let released = 0;
    Object.defineProperty(document, "pointerLockElement", { configurable: true, get: () => (released ? null : canvas) });
    document.exitPointerLock = () => { released++; };
    useWalk.getState().report({ pointerLocked: true });
    const { unmount } = renderHook(() => useWalkInput(canvas));
    unmount();
    expect(released).toBe(1);
    expect(useWalk.getState().pointerLocked).toBe(false);
  });
});
