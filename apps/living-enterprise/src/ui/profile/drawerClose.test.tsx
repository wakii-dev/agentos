/**
 * Escape closes the profile dialog at once (stage 6A, smoke "a worker can be selected"): the store
 * clears the selection on the key press, but the drawer then slides out for 280 ms of animation,
 * which a software renderer at ~1 frame per second stretched past five seconds. During that exit
 * the old drawer still exposed role="dialog" + aria-modal and took clicks. Closed is a state:
 * the leaving drawer is out of the accessibility tree and inert from the first render after close.
 */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { useStore } from "@/engine/store";
import { setLocale } from "@/i18n";
import { WorkerProfilePanel } from "@/ui/WorkerProfilePanel";

const store = () => useStore.getState();

describe("worker profile drawer closing", () => {
  beforeEach(() => { setLocale("vi"); store().selectWorker(null); });
  afterEach(() => { cleanup(); store().selectWorker(null); });

  it("is no longer a dialog, and takes no input, while it slides out after Escape", () => {
    render(<WorkerProfilePanel />);
    const worker = store().workers[0];
    act(() => store().selectWorker(worker.id));
    const dialog = screen.getByRole("dialog");
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    act(() => { fireEvent.keyDown(dialog, { key: "Escape" }); });
    expect(store().selectedWorkerId).toBeNull();
    // Still in the DOM: the exit animation has not run (no frames in jsdom) — that is the window under test.
    const leaving = screen.getByTestId("worker-profile").closest("aside");
    expect(leaving).not.toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(leaving!.getAttribute("aria-hidden")).toBe("true");
    expect(leaving!.hasAttribute("inert")).toBe(true);
  });

  it("stays a dialog when the selection moves to someone else", () => {
    render(<WorkerProfilePanel />);
    const [a, b] = store().workers;
    act(() => store().selectWorker(a.id));
    act(() => store().selectWorker(b.id));
    const dialog = screen.getByRole("dialog");
    expect(dialog.getAttribute("data-worker-id")).toBe(b.id);
    expect(dialog.closest("aside")!.hasAttribute("inert")).toBe(false);
  });
});
