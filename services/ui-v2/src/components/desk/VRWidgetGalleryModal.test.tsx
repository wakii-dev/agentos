import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { VRWidgetGalleryModal } from "./VRWidgetGalleryModal";

describe("VRWidgetGalleryModal", () => {
  it("filters between Core and Add-on widgets and lets users create and mount custom widgets", () => {
    const onAddWidget = vi.fn();
    const onCreateCustomDef = vi.fn();

    render(
      <VRWidgetGalleryModal
        open
        activeWorkspaceName="Làm việc"
        activeWorkspaceId="ws1"
        widgets={[]}
        customDefs={[]}
        onClose={vi.fn()}
        onAddWidget={onAddWidget}
        onCreateCustomDef={onCreateCustomDef}
        onDeleteCustomDef={vi.fn()}
        onRemoveWidget={vi.fn()}
        onClearWorkspaceWidgets={vi.fn()}
      />,
    );

    // Core tab shows Core widget and mounts it
    fireEvent.click(screen.getByTestId("vr-widget-tab-core"));
    expect(screen.getByTestId("vr-widget-add-agent_pulse")).toBeTruthy();
    expect(screen.queryByTestId("vr-widget-add-sticky_note")).toBeNull();
    fireEvent.click(screen.getByTestId("vr-widget-add-agent_pulse"));
    expect(onAddWidget).toHaveBeenCalledWith("agent_pulse");

    // Custom Add-on builder tab creates and mounts a custom metric widget
    fireEvent.click(screen.getByTestId("vr-widget-tab-custom"));
    fireEvent.change(screen.getByTestId("vr-custom-widget-title"), { target: { value: "PR hôm nay" } });
    fireEvent.click(screen.getByTestId("vr-custom-widget-create"));
    expect(onCreateCustomDef).toHaveBeenCalledWith(
      expect.objectContaining({ kind: "metric_card", title: "PR hôm nay" }),
      true,
    );
  });

  it("shows Full vs Minimal slot counts and toggles widget display modes", () => {
    const onPromoteWidget = vi.fn();
    const onMinimizeWidget = vi.fn();
    const widgets = [
      { id: "w1", type: "kpi_sla" as const, workspaceId: "ws1" as const, x: 16, y: 16, width: 288, height: 144, z: 11, displayMode: "full" as const },
      { id: "w2", type: "clock_focus" as const, workspaceId: "ws1" as const, x: 32, y: 32, width: 256, height: 144, z: 12, displayMode: "full" as const },
      { id: "w3", type: "todo_list" as const, workspaceId: "ws1" as const, x: 48, y: 48, width: 272, height: 240, z: 13, displayMode: "full" as const },
      { id: "w4", type: "sticky_note" as const, workspaceId: "ws1" as const, x: 64, y: 64, width: 256, height: 208, z: 14, displayMode: "minimal" as const },
    ];

    render(
      <VRWidgetGalleryModal
        open
        activeWorkspaceName="Làm việc"
        activeWorkspaceId="ws1"
        widgets={widgets}
        customDefs={[]}
        onClose={vi.fn()}
        onAddWidget={vi.fn()}
        onCreateCustomDef={vi.fn()}
        onDeleteCustomDef={vi.fn()}
        onRemoveWidget={vi.fn()}
        onPromoteWidget={onPromoteWidget}
        onMinimizeWidget={onMinimizeWidget}
        onClearWorkspaceWidgets={vi.fn()}
      />,
    );

    expect(screen.getByText(/Đầy đủ: 3\/3 · Minimal: 1/)).toBeTruthy();
    fireEvent.click(screen.getByTestId("vr-widget-tab-mounted"));
    fireEvent.click(screen.getAllByText("Thu gọn")[0]);
    expect(onMinimizeWidget).toHaveBeenCalledWith("w1");
    fireEvent.click(screen.getByText("Mở đầy đủ"));
    expect(onPromoteWidget).toHaveBeenCalledWith("w4");
  });

  it("supports changing full slot limit and disables adding when at the 24-widget cap", () => {
    const onChangeMaxFullSlots = vi.fn();
    const capped = Array.from({ length: 24 }, (_, idx) => ({
      id: `cap_${idx}`,
      type: "sticky_note" as const,
      workspaceId: "ws1" as const,
      x: 16,
      y: 16,
      width: 256,
      height: 208,
      z: 11 + (idx % 10),
      displayMode: idx < 3 ? ("full" as const) : ("minimal" as const),
    }));

    render(
      <VRWidgetGalleryModal
        open
        activeWorkspaceName="Làm việc"
        activeWorkspaceId="ws1"
        widgets={capped}
        customDefs={[]}
        maxFullSlots={3}
        onChangeMaxFullSlots={onChangeMaxFullSlots}
        onClose={vi.fn()}
        onAddWidget={vi.fn()}
        onCreateCustomDef={vi.fn()}
        onDeleteCustomDef={vi.fn()}
        onRemoveWidget={vi.fn()}
        onClearWorkspaceWidgets={vi.fn()}
      />,
    );

    expect(screen.getByText(/Tổng: 24\/24/)).toBeTruthy();
    fireEvent.click(screen.getByTestId("vr-widget-slot-limit-4"));
    expect(onChangeMaxFullSlots).toHaveBeenCalledWith(4);
    expect((screen.getByTestId("vr-widget-add-agent_pulse") as HTMLButtonElement).disabled).toBe(true);
  });
});
