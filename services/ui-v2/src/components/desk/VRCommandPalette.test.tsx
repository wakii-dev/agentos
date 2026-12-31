import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { VRCommandPalette } from "./VRCommandPalette";

describe("VRCommandPalette", () => {
  it("supports arrow-key navigation, preset items, and Enter to execute the selected option", () => {
    const onClose = vi.fn();
    const onRunAction = vi.fn();
    const onSelectPreset = vi.fn();

    render(
      <VRCommandPalette
        open
        onClose={onClose}
        bots={[]}
        tasks={[]}
        gates={[]}
        tickets={[]}
        presets={[
          {
            id: "preset-sprint",
            name: "Sprint Daily",
            panels: [],
            updatedAt: new Date().toISOString(),
            isDefault: true,
          },
        ]}
        actions={[
          {
            id: "act-workload",
            group: "Lệnh",
            title: "Tải bot",
            run: onRunAction,
          },
        ]}
        onSelectBot={vi.fn()}
        onSelectGate={vi.fn()}
        onSelectTicket={vi.fn()}
        onSelectTask={vi.fn()}
        onSelectPreset={onSelectPreset}
      />,
    );

    const input = screen.getByTestId("vr-palette-input");
    const actionItem = screen.getByTestId("vr-palette-item-act-workload");
    const presetItem = screen.getByTestId("vr-palette-item-preset-preset-sprint");

    expect(actionItem.getAttribute("aria-selected")).toBe("true");
    expect(presetItem.getAttribute("aria-selected")).toBe("false");

    // ArrowDown moves selection to preset item
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(presetItem.getAttribute("aria-selected")).toBe("true");

    // Enter executes the highlighted preset item and closes the palette
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSelectPreset).toHaveBeenCalledWith(expect.objectContaining({ id: "preset-sprint" }));
    expect(onRunAction).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
