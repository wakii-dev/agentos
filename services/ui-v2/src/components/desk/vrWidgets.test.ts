import { beforeEach, describe, expect, it } from "vitest";
import {
  getVisibleWidgets,
  loadCustomWidgetDefs,
  loadDeskWidgets,
  MAX_FULL_WIDGET_SLOTS,
  minimizeWidget,
  normalizeWidgetZIndices,
  partitionWorkspaceWidgets,
  promoteWidgetToFull,
  sanitizeCustomWidgetDefs,
  sanitizeSafeHttpUrl,
  saveCustomWidgetDefs,
  saveDeskWidgets,
  spawnDeskWidget,
  WIDGET_REGISTRY,
  WIDGET_Z_CEIL,
  type CustomWidgetDefinition,
} from "./vrWidgets";

describe("vrWidgets", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("separates Core and Add-on widgets inside the registry", () => {
    const core = WIDGET_REGISTRY.filter((w) => w.group === "core");
    const addons = WIDGET_REGISTRY.filter((w) => w.group === "addon");
    expect(core.length).toBeGreaterThanOrEqual(2);
    expect(addons.length).toBeGreaterThanOrEqual(5);
  });

  it("spawns snapped widgets and filters by active workspace + pinned status", () => {
    const r1 = spawnDeskWidget([], "kpi_sla", "ws1", 1280, 720, true);
    const r2 = spawnDeskWidget(r1.widgets, "sticky_note", "ws2", 1280, 720, true);
    expect(r1.created.x % 16).toBe(0);
    expect(r1.created.y % 16).toBe(0);

    const pinned = r2.widgets.map((w) =>
      w.id === r1.created.id ? { ...w, pinnedAcrossWorkspaces: true } : w,
    );
    expect(getVisibleWidgets(pinned, "ws1").map((w) => w.id)).toEqual([r1.created.id]);
    expect(getVisibleWidgets(pinned, "ws2").length).toBe(2);
    expect(getVisibleWidgets(pinned, "ws3").map((w) => w.id)).toEqual([r1.created.id]);
  });

  it("rejects unsafe non-http(s) URLs in custom link/embed add-on definitions", () => {
    expect(sanitizeSafeHttpUrl("javascript:alert(1)")).toBeNull();
    expect(sanitizeSafeHttpUrl("data:text/html,<h1>x</h1>")).toBeNull();
    expect(sanitizeSafeHttpUrl("https://grafana.example.com/d/1")).toBe("https://grafana.example.com/d/1");

    const sanitized = sanitizeCustomWidgetDefs([
      {
        id: "c1",
        kind: "link_board",
        title: "Tools",
        links: [
          { id: "l1", label: "Bad", url: "javascript:void(0)" },
          { id: "l2", label: "Docs", url: "https://docs.example.com" },
        ],
      },
      { id: "c2", kind: "embed_frame", title: "Unsafe", embedUrl: "javascript:alert(1)" },
    ]);
    expect(sanitized.length).toBe(2);
    expect(sanitized[0].links?.length).toBe(1);
    expect(sanitized[0].links?.[0].label).toBe("Docs");
    expect(sanitized[1].embedUrl).toBeUndefined();
  });

  it("isolates mounted widgets and custom widget definitions per user account", () => {
    const def: CustomWidgetDefinition = {
      id: "c_alice",
      kind: "metric_card",
      title: "PR reviewed",
      metricValue: 3,
      metricTarget: 10,
      metricUnit: "PR",
    };
    const spawned = spawnDeskWidget([], "custom_addon", "ws1", 1280, 720, true, def).widgets;

    saveCustomWidgetDefs("alice@example.com", [def]);
    saveDeskWidgets("alice@example.com", spawned);

    expect(loadCustomWidgetDefs("alice@example.com").length).toBe(1);
    expect(loadDeskWidgets("alice@example.com").length).toBe(1);
    expect(loadCustomWidgetDefs("bob@example.com").length).toBe(0);
    expect(loadDeskWidgets("bob@example.com").length).toBe(0);
  });

  it("caps full expanded slots and auto-docks extra widgets into minimal mode", () => {
    let list = spawnDeskWidget([], "kpi_sla", "ws1", 1280, 720, true).widgets;
    list = spawnDeskWidget(list, "clock_focus", "ws1", 1280, 720, true).widgets;
    list = spawnDeskWidget(list, "todo_list", "ws1", 1280, 720, true).widgets;
    const fourth = spawnDeskWidget(list, "sticky_note", "ws1", 1280, 720, true);

    expect(MAX_FULL_WIDGET_SLOTS).toBe(3);
    expect(fourth.created.displayMode).toBe("minimal");
    const part = partitionWorkspaceWidgets(fourth.widgets, "ws1");
    expect(part.full.length).toBe(3);
    expect(part.minimal.map((w) => w.id)).toEqual([fourth.created.id]);

    // Promoting minimal widget swaps out the lowest-z unlocked full widget
    const promoted = promoteWidgetToFull(fourth.widgets, fourth.created.id, "ws1");
    expect(promoted.blockedByLocked).toBe(false);
    expect(promoted.swappedOutId).toBe(list[0].id);
    const afterSwap = partitionWorkspaceWidgets(promoted.widgets, "ws1");
    expect(afterSwap.fullIds.has(fourth.created.id)).toBe(true);
    expect(afterSwap.fullIds.has(list[0].id)).toBe(false);

    // Manual minimize leaves slot free without deleting widget
    const minimized = minimizeWidget(promoted.widgets, fourth.created.id);
    const afterMin = partitionWorkspaceWidgets(minimized, "ws1");
    expect(afterMin.full.length).toBe(2);
    expect(afterMin.minimal.length).toBe(2);
  });

  it("refuses to auto-swap out when every full slot widget is locked", () => {
    let list = spawnDeskWidget([], "kpi_sla", "ws1", 1280, 720, true).widgets;
    list = spawnDeskWidget(list, "clock_focus", "ws1", 1280, 720, true).widgets;
    list = spawnDeskWidget(list, "todo_list", "ws1", 1280, 720, true).widgets;
    list = list.map((w) => ({ ...w, locked: true }));
    const fourth = spawnDeskWidget(list, "sticky_note", "ws1", 1280, 720, true);

    const res = promoteWidgetToFull(fourth.widgets, fourth.created.id, "ws1");
    expect(res.blockedByLocked).toBe(true);
    expect(res.swappedOutId).toBeNull();
  });

  it("does not collapse widgets in other workspaces when swapping slots in ws1", () => {
    let list = spawnDeskWidget([], "kpi_sla", "ws1", 1280, 720, true).widgets;
    list = spawnDeskWidget(list, "clock_focus", "ws1", 1280, 720, true).widgets;
    list = spawnDeskWidget(list, "todo_list", "ws1", 1280, 720, true).widgets;
    const ws1Fourth = spawnDeskWidget(list, "sticky_note", "ws1", 1280, 720, true);
    const ws2Full = spawnDeskWidget(ws1Fourth.widgets, "agent_pulse", "ws2", 1280, 720, true);

    expect(ws2Full.created.displayMode).toBe("full");

    const swapped = promoteWidgetToFull(ws2Full.widgets, ws1Fourth.created.id, "ws1");
    const ws2After = swapped.widgets.find((w) => w.id === ws2Full.created.id);
    expect(ws2After?.displayMode).toBe("full");
  });

  it("keeps widget z-indices bounded under WIDGET_Z_CEIL and places new widgets without overlap", () => {
    let list = spawnDeskWidget([], "kpi_sla", "ws1", 1280, 720, true).widgets;
    const second = spawnDeskWidget(list, "clock_focus", "ws1", 1280, 720, true);
    list = second.widgets;

    const a = list[0];
    const b = list[1];
    const overlaps =
      a.x < b.x + b.width && a.x + a.width > b.x && a.y < b.y + b.height && a.y + a.height > b.y;
    expect(overlaps).toBe(false);

    // Repeatedly bring widgets to front beyond WIDGET_Z_CEIL
    for (let i = 0; i < 100; i += 1) {
      list = normalizeWidgetZIndices(list, i % 2 === 0 ? a.id : b.id);
    }
    const maxZ = Math.max(...list.map((w) => w.z));
    expect(maxZ).toBeLessThanOrEqual(WIDGET_Z_CEIL);
  });
});
