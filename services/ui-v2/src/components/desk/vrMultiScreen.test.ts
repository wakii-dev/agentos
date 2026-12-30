import { beforeEach, describe, expect, it } from "vitest";
import {
  clampExtraScreen,
  createDefaultMultiScreenState,
  getVisibleScreensForWorkspace,
  loadMultiScreenState,
  saveMultiScreenState,
  spawnExtraScreen,
  tileScreensOnWorkspace,
  type ExtraScreenItem,
} from "./vrMultiScreen";

describe("vrMultiScreen", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("spawns screens with grid snap, cascading offset, and incrementing z-order", () => {
    const initial = createDefaultMultiScreenState();
    const first = spawnExtraScreen(initial, { kind: "bot", title: "Agent A", botId: "b1" }, 1360, 720, true);
    const second = spawnExtraScreen(first.state, { kind: "notes", title: "Ghi chú" }, 1360, 720, true);

    expect(first.created.workspaceId).toBe("ws1");
    expect(first.created.x % 16).toBe(0);
    expect(first.created.y % 16).toBe(0);
    expect(second.created.x).toBeGreaterThan(first.created.x);
    expect(second.created.y).toBeGreaterThan(first.created.y);
    expect(second.created.z).toBeGreaterThan(first.created.z);
    expect(second.state.screens.length).toBe(2);
  });

  it("clamps oversized or off-screen windows inside viewport bounds", () => {
    const oversized: ExtraScreenItem = {
      id: "scr_test",
      workspaceId: "ws1",
      kind: "bot",
      title: "Wide",
      x: 2000,
      y: -50,
      width: 1800,
      height: 1200,
      z: 25,
    };
    const clamped = clampExtraScreen(oversized, 1024, 600);
    expect(clamped.width).toBeLessThanOrEqual(1024 - 8);
    expect(clamped.height).toBeLessThanOrEqual(600 - 68 - 8);
    expect(clamped.x).toBeGreaterThanOrEqual(0);
    expect(clamped.y).toBeGreaterThanOrEqual(0);
    expect(clamped.x + clamped.width).toBeLessThanOrEqual(1024);
  });

  it("filters visible screens by workspace and keeps pinned screens visible everywhere", () => {
    const s0 = createDefaultMultiScreenState();
    const r1 = spawnExtraScreen(s0, { kind: "tasks", title: "Tasks", workspaceId: "ws1" });
    const r2 = spawnExtraScreen(r1.state, { kind: "tickets", title: "Tickets", workspaceId: "ws2" });
    const state = {
      ...r2.state,
      screens: r2.state.screens.map((s) => (s.id === r1.created.id ? { ...s, pinnedAcrossWorkspaces: true } : s)),
    };

    const ws1Visible = getVisibleScreensForWorkspace(state, "ws1");
    const ws2Visible = getVisibleScreensForWorkspace(state, "ws2");
    const ws3Visible = getVisibleScreensForWorkspace(state, "ws3");

    expect(ws1Visible.map((s) => s.id)).toEqual([r1.created.id]);
    expect(ws2Visible.map((s) => s.id)).toEqual([r1.created.id, r2.created.id]);
    expect(ws3Visible.map((s) => s.id)).toEqual([r1.created.id]);
  });

  it("tiles multiple non-minimized screens on the active workspace without exceeding stage bounds", () => {
    let state = createDefaultMultiScreenState();
    state = spawnExtraScreen(state, { kind: "bot", title: "A" }, 1280, 720).state;
    state = spawnExtraScreen(state, { kind: "notes", title: "B" }, 1280, 720).state;
    state = spawnExtraScreen(state, { kind: "inbox", title: "C" }, 1280, 720).state;

    const tiled = tileScreensOnWorkspace(state, 1280, 720);
    expect(tiled.screens.length).toBe(3);

    const [a, b, c] = tiled.screens;
    expect(a.x + a.width).toBeLessThanOrEqual(b.x);
    expect(a.y + a.height).toBeLessThanOrEqual(c.y);
    for (const s of tiled.screens) {
      expect(s.x).toBeGreaterThanOrEqual(0);
      expect(s.y).toBeGreaterThanOrEqual(0);
      expect(s.x + s.width).toBeLessThanOrEqual(1280);
      expect(s.y + s.height).toBeLessThanOrEqual(720 - 68);
    }
  });

  it("isolates persisted multi-screen state per user account", () => {
    const alice = spawnExtraScreen(
      { ...createDefaultMultiScreenState(), activeWorkspace: "ws2", workspaceNames: { ws1: "Dev", ws2: "Ops", ws3: "Deep" } },
      { kind: "notes", title: "Alice Note", workspaceId: "ws2" },
    ).state;

    saveMultiScreenState("alice@example.com", alice);

    const loadedAlice = loadMultiScreenState("alice@example.com");
    const loadedBob = loadMultiScreenState("bob@example.com");

    expect(loadedAlice.activeWorkspace).toBe("ws2");
    expect(loadedAlice.workspaceNames.ws2).toBe("Ops");
    expect(loadedAlice.screens.length).toBe(1);
    expect(loadedAlice.screens[0].title).toBe("Alice Note");

    expect(loadedBob.activeWorkspace).toBe("ws1");
    expect(loadedBob.screens.length).toBe(0);
  });
});
