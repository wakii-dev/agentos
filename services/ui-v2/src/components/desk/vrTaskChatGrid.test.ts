import { describe, expect, it } from "vitest";
import {
  closeTaskChatPanel,
  computeDynamicChatGridSlots,
  DEFAULT_HOME_DESKTOP_CONFIG,
  minimizeTaskChatPanel,
  moveHomeWidget,
  openTaskChatPanel,
  partitionTaskChatPanels,
  pinHomeBuiltInWidget,
  pinHomeCustomWidget,
  removeHomeWidget,
  resizeHomeWidget,
  restoreTaskChatPanel,
  type TaskChatPanelItem,
} from "./vrTaskChatGrid";

describe("vrTaskChatGrid dynamic 1–6 layout", () => {
  it("computes exact row/column spans matching user spec for 1..6 chats", () => {
    expect(computeDynamicChatGridSlots(0)).toEqual({ rows: 1, colSpans: [], label: "0/6" });
    expect(computeDynamicChatGridSlots(1)).toEqual({ rows: 1, colSpans: [6], label: "1/6 · Full" });
    expect(computeDynamicChatGridSlots(2)).toEqual({ rows: 1, colSpans: [3, 3], label: "2/6 · 50/50" });
    expect(computeDynamicChatGridSlots(3)).toEqual({ rows: 1, colSpans: [2, 2, 2], label: "3/6 · 3 cột" });
    expect(computeDynamicChatGridSlots(4)).toEqual({ rows: 2, colSpans: [2, 2, 2, 6], label: "4/6 · 3+1" });
    expect(computeDynamicChatGridSlots(5)).toEqual({ rows: 2, colSpans: [2, 2, 2, 3, 3], label: "5/6 · 3+2" });
    expect(computeDynamicChatGridSlots(6)).toEqual({ rows: 2, colSpans: [2, 2, 2, 2, 2, 2], label: "6/6 · 3+3" });
  });

  it("auto-minimizes the oldest visible chat into Messenger dock when opening a 7th", () => {
    let panels: TaskChatPanelItem[] = [];
    for (let i = 1; i <= 7; i += 1) {
      panels = openTaskChatPanel(
        panels,
        { id: `t_${i}`, source: "firebase", title: `Task ${i}` },
        i * 100,
      );
    }
    const { visible, minimized, placement } = partitionTaskChatPanels(panels);
    expect(visible).toHaveLength(6);
    expect(minimized.map((m) => m.id)).toEqual(["t_1"]);
    expect(placement.label).toBe("6/6 · 3+3");
  });

  it("reflows remaining chats when minimizing and restores cleanly", () => {
    let panels: TaskChatPanelItem[] = [];
    for (let i = 1; i <= 4; i += 1) {
      panels = openTaskChatPanel(panels, { id: `t_${i}`, source: "jira", title: `Jira ${i}` }, i * 10);
    }
    expect(partitionTaskChatPanels(panels).placement.label).toBe("4/6 · 3+1");

    panels = minimizeTaskChatPanel(panels, "t_2");
    expect(partitionTaskChatPanels(panels).placement.label).toBe("3/6 · 3 cột");
    expect(partitionTaskChatPanels(panels).minimized.map((p) => p.id)).toEqual(["t_2"]);

    panels = restoreTaskChatPanel(panels, "t_2", 999);
    expect(partitionTaskChatPanels(panels).placement.label).toBe("4/6 · 3+1");

    panels = closeTaskChatPanel(panels, "t_1");
    expect(panels).toHaveLength(3);
  });

  it("pins, resizes, reorders, and removes built-in & custom macOS Home widgets", () => {
    let cfg = DEFAULT_HOME_DESKTOP_CONFIG;
    cfg = pinHomeBuiltInWidget(cfg, "sessions");
    expect(cfg.widgets.some((w) => w.builtInId === "sessions")).toBe(true);

    cfg = pinHomeCustomWidget(cfg, "c_kpi_1", "M");
    expect(cfg.widgets.some((w) => w.customDefId === "c_kpi_1" && w.size === "M")).toBe(true);

    cfg = resizeHomeWidget(cfg, "hw_custom_c_kpi_1", "L");
    expect(cfg.widgets.find((w) => w.customDefId === "c_kpi_1")?.size).toBe("L");

    const prevIndex = cfg.widgets.findIndex((w) => w.customDefId === "c_kpi_1");
    cfg = moveHomeWidget(cfg, "hw_custom_c_kpi_1", -1);
    expect(cfg.widgets.findIndex((w) => w.customDefId === "c_kpi_1")).toBe(prevIndex - 1);

    cfg = removeHomeWidget(cfg, "hw_custom_c_kpi_1");
    expect(cfg.widgets.some((w) => w.customDefId === "c_kpi_1")).toBe(false);
  });
});
