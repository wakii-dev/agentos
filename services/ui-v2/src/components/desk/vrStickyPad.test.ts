import { beforeEach, describe, expect, it } from "vitest";
import {
  applyMarkdownSnippet,
  countWordsAndChars,
  createDefaultStickyPad,
  loadStickyPads,
  removeStickyPadEntry,
  saveStickyPadEntry,
  summarizeStickyPadMarkdown,
  toggleMarkdownCheckboxAtLine,
} from "./vrStickyPad";

describe("vrStickyPad", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("isolates auto-saved sticky pad content and customization per user account", () => {
    const pad = {
      ...createDefaultStickyPad("# Sprint\n- [ ] Ship widget"),
      title: "Sprint Pad",
      color: "emerald" as const,
      fontSize: "lg" as const,
      viewMode: "split" as const,
      updatedAt: "2026-12-30T00:00:00.000Z",
    };

    saveStickyPadEntry("alice@example.com", "w1", pad);
    expect(loadStickyPads("alice@example.com").w1?.title).toBe("Sprint Pad");
    expect(loadStickyPads("alice@example.com").w1?.color).toBe("emerald");
    expect(loadStickyPads("bob@example.com").w1).toBeUndefined();

    removeStickyPadEntry("alice@example.com", "w1");
    expect(loadStickyPads("alice@example.com").w1).toBeUndefined();
  });

  it("summarizes markdown headings and checklists cleanly for minimal strip readouts", () => {
    expect(summarizeStickyPadMarkdown("\n## Release Checklist\n- item")).toBe("Release Checklist");
    expect(summarizeStickyPadMarkdown("- [ ] Fix **urgent** bug")).toBe("Fix urgent bug");
    expect(summarizeStickyPadMarkdown("   \n  ")).toBe("Trống");
  });

  it("toggles markdown checklist items and wraps formatting snippets", () => {
    const toggled = toggleMarkdownCheckboxAtLine("- [ ] Task A\n- [x] Task B", 0);
    expect(toggled).toBe("- [x] Task A\n- [x] Task B");
    expect(toggleMarkdownCheckboxAtLine(toggled, 1)).toBe("- [x] Task A\n- [ ] Task B");

    const wrapped = applyMarkdownSnippet("hello world", 6, 11, "bold");
    expect(wrapped.value).toBe("hello **world**");

    const headed = applyMarkdownSnippet("Intro\nTitle", 6, 11, "heading");
    expect(headed.value).toBe("Intro\n## Title");

    expect(countWordsAndChars("one two three")).toEqual({ words: 3, chars: 13 });
  });
});
