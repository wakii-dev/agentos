/**
 * The window and its side column (#3306): jsdom does no layout, so this pins the rules that
 * the sizes rest on; the pixels were measured in a browser at the smallest window.
 */
import { act, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import tauri from "../../src-tauri/tauri.conf.json";
import type { Transport } from "../api";
import { ConversationSidebar } from "./ConversationSidebar";
import { clampAsideWidth, fitAsideWidth } from "./ChatAsideSplitter";

/** Five tabs on one line, measured: 344 px + the border. */
const TABS = 346;

describe("the smallest window", () => {
  const main = tauri.app.windows.find((w) => w.label === "main")!;

  it("cannot be made smaller than the layout holds, and is never taller than the screen", () => {
    const { minWidth = 0, minHeight = 0, preventOverflow } = main as Record<string, unknown> as
      { minWidth?: number; minHeight?: number; preventOverflow?: boolean };
    // Padding 40, the folded list 44, gaps and splitter 34, the side column, a chat one can read.
    expect(minWidth - 40 - 44 - 34 - clampAsideWidth(0)).toBeGreaterThanOrEqual(480);
    // A 1366x768 laptop scaled to 125% has 1093x614 to give.
    expect(minWidth).toBeLessThanOrEqual(1093);
    expect(minHeight).toBeLessThanOrEqual(566);
    expect(preventOverflow).toBe(true);
  });

  it("folds the conversation list when the window gets too narrow, and brings it back", () => {
    const width = vi.spyOn(window, "innerWidth", "get").mockReturnValue(1400);
    const transport = { conversations: () => new Promise(() => {}) } as unknown as Transport;
    render(<ConversationSidebar transport={transport} activeId="" refreshKey={0} onOpen={vi.fn()} onNew={vi.fn()} onHidden={vi.fn()} />);
    const open = () => screen.getByTestId("conversation-sidebar").dataset.open;
    expect(open()).toBe("true");
    for (const [px, shown] of [[1000, "false"], [1400, "true"]] as const) {
      width.mockReturnValue(px);
      act(() => void window.dispatchEvent(new Event("resize")));
      expect(open()).toBe(shown);
    }
    width.mockRestore();
  });

  it("gives the chat its room in a small window without forgetting the width that was dragged", () => {
    expect(fitAsideWidth(640, 1000)).toBe(420);
    expect(fitAsideWidth(640, 1900)).toBe(640);
    expect(fitAsideWidth(352, 600)).toBe(352);
  });

  it("keeps the five tabs on one line whatever width was stored", () => {
    expect(clampAsideWidth(280)).toBeGreaterThanOrEqual(TABS);
    expect(clampAsideWidth(Number.NaN)).toBeGreaterThanOrEqual(TABS);
  });
});
