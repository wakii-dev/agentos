/**
 * The render quality is kept for the next visit (owner 2026-11-08: Smooth "Mượt" must stay on once
 * chosen), with the display preset's storage pattern: anything unknown falls back to "auto".
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { loadQuality, parseStoredQuality, QUALITY_IDS, QUALITY_KEY, saveQuality } from "./quality";
import { useStore } from "./store";

afterEach(() => { localStorage.removeItem(QUALITY_KEY); vi.restoreAllMocks(); useStore.setState({ quality: "auto" }); });

describe("stored quality", () => {
  it("reads every known quality back and anything else as auto", () => {
    for (const q of QUALITY_IDS) expect(parseStoredQuality(q)).toBe(q);
    for (const raw of [null, "", "ultra", "SMOOTH", "{}"]) expect(parseStoredQuality(raw)).toBe("auto");
    expect(QUALITY_IDS).toContain("smooth");
  });

  it("setQuality persists the choice; the next visit starts on it", () => {
    useStore.getState().setQuality("smooth");
    expect(useStore.getState().quality).toBe("smooth");
    expect(localStorage.getItem(QUALITY_KEY)).toBe("smooth");
    expect(loadQuality()).toBe("smooth");
  });

  it("still applies the choice when storage throws (private mode)", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("quota"); });
    vi.spyOn(console, "warn").mockImplementation(() => {});
    expect(() => saveQuality("smooth")).not.toThrow();
    useStore.getState().setQuality("smooth");
    expect(useStore.getState().quality).toBe("smooth");
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("denied"); });
    expect(loadQuality()).toBe("auto");
  });
});
