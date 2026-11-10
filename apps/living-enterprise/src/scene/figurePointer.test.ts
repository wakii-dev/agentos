/**
 * A figure that unmounts under the pointer (its floor leaves the view) lets go of its hover, the pointer cursor and a
 * long press still timing (P3): before, the cursor stayed a hand and the press opened a menu for a figure that was gone.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ThreeEvent } from "@react-three/fiber";
import { useStore } from "@/engine/store";
import { useFigureMenu } from "@/ui/shell/figureMenuStore";
import { HOVER_GRACE_MS } from "./NameplateHover";
import { figureHandlers, LONG_PRESS_MS, releaseFigure } from "./figurePointer";

const ev = (pointerType = "mouse") => ({ stopPropagation() {}, nativeEvent: { pointerType, clientX: 10, clientY: 20, preventDefault() {} } }) as unknown as ThreeEvent<PointerEvent>;

afterEach(() => { vi.useRealTimers(); useStore.getState().hoverWorker(null); document.body.style.cursor = ""; });

describe("figurePointer: a figure that unmounts lets go", () => {
  it("drops its hover and the pointer cursor", () => {
    vi.useFakeTimers();
    const h = figureHandlers("w_a");
    h.onPointerOver(ev());
    expect(useStore.getState().hoveredWorkerId).toBe("w_a");
    expect(document.body.style.cursor).toBe("pointer");
    releaseFigure("w_a");
    vi.advanceTimersByTime(HOVER_GRACE_MS + 1);
    expect(useStore.getState().hoveredWorkerId).toBeNull();
    expect(document.body.style.cursor).toBe("");
  });

  it("cancels its long press, so no menu opens for it", () => {
    vi.useFakeTimers();
    const open = vi.spyOn(useFigureMenu.getState(), "open");
    figureHandlers("w_b").onPointerDown(ev("touch"));
    releaseFigure("w_b");
    vi.advanceTimersByTime(LONG_PRESS_MS + 1);
    expect(open).not.toHaveBeenCalled();
    open.mockRestore();
  });

  it("leaves another figure's hover alone", () => {
    vi.useFakeTimers();
    figureHandlers("w_c").onPointerOver(ev());
    releaseFigure("w_d");
    vi.advanceTimersByTime(HOVER_GRACE_MS + 1);
    expect(useStore.getState().hoveredWorkerId).toBe("w_c");
    expect(document.body.style.cursor).toBe("pointer");
  });
});
