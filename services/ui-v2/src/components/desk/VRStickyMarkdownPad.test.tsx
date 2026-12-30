import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { VRStickyMarkdownPad } from "./VRStickyMarkdownPad";
import { createDefaultStickyPad } from "./vrStickyPad";

describe("VRStickyMarkdownPad", () => {
  it("renders safe markdown preview, toggles checkboxes, and rejects javascript links", () => {
    const onUpdatePad = vi.fn();
    const pad = {
      ...createDefaultStickyPad(
        "# Plan\n- [ ] Ship pad\n**Bold** [Docs](https://example.com) [Bad](javascript:alert(1))",
      ),
      viewMode: "preview" as const,
    };

    render(
      <VRStickyMarkdownPad
        widgetId="pad_1"
        pad={pad}
        deskNotesFallback=""
        onUpdatePad={onUpdatePad}
      />,
    );

    const preview = screen.getByTestId("sticky-pad-preview");
    expect(preview.textContent).toContain("Plan");
    expect(preview.querySelector("a[href^='https://example.com']")).toBeTruthy();
    expect(preview.querySelector("a[href^='javascript:']")).toBeNull();

    const checkbox = preview.querySelector("input[type='checkbox']") as HTMLInputElement;
    fireEvent.click(checkbox);
    expect(onUpdatePad).toHaveBeenCalledWith(
      "pad_1",
      expect.objectContaining({
        content: expect.stringContaining("- [x] Ship pad"),
      }),
      true,
    );
  });

  it("exposes customization controls for title, color, and font size", () => {
    const onUpdatePad = vi.fn();
    render(
      <VRStickyMarkdownPad
        widgetId="pad_2"
        pad={createDefaultStickyPad("hello")}
        deskNotesFallback="Existing desk note"
        onUpdatePad={onUpdatePad}
      />,
    );

    fireEvent.click(screen.getByTestId("sticky-pad-settings-btn-pad_2"));
    fireEvent.click(screen.getByTestId("sticky-pad-color-sky"));
    expect(onUpdatePad).toHaveBeenCalledWith(
      "pad_2",
      expect.objectContaining({ color: "sky" }),
      true,
    );

    fireEvent.click(screen.getByTestId("sticky-pad-font-lg"));
    expect(onUpdatePad).toHaveBeenCalledWith(
      "pad_2",
      expect.objectContaining({ fontSize: "lg" }),
      true,
    );

    fireEvent.change(screen.getByTestId("sticky-pad-title-input-pad_2"), {
      target: { value: "Meeting Notes" },
    });
    expect(onUpdatePad).toHaveBeenCalledWith(
      "pad_2",
      expect.objectContaining({ title: "Meeting Notes" }),
      false,
    );
  });
});
