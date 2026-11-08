import { describe, expect, it } from "vitest";
import { INITIAL_ADAPTIVE, MAX_DECLINES, SMOOTH_DPR, SMOOTH_FIGURE_DRIVE, initialAdaptive, nextAdaptive, renderProfile, type AdaptiveEvent, type AdaptiveState, isSoftwareRenderer } from "./adaptiveQuality";

const run = (events: AdaptiveEvent[], from: AdaptiveState = INITIAL_ADAPTIVE) => events.reduce(nextAdaptive, from);

describe("adaptive render tier", () => {
  it("never degrades a machine that keeps holding its frame rate", () => {
    // Regression: 4 inclines in ~10 s used to reach the monitor's fallback, which degraded the scene.
    expect(run(Array<AdaptiveEvent>(1000).fill("incline")).degraded).toBe(false);
  });

  it("degrades on a sustained decline and counts it once", () => {
    expect(run(["decline", "decline", "decline"])).toEqual({ degraded: true, declines: 1 });
  });

  it("recovers from one transient decline", () => {
    expect(run(["decline", "incline"])).toEqual({ degraded: false, declines: 1 });
  });

  it("stops oscillating: stays degraded after the last allowed decline", () => {
    const events = Array.from({ length: MAX_DECLINES }, () => ["decline", "incline"] as AdaptiveEvent[]).flat();
    expect(run(events)).toEqual({ degraded: true, declines: MAX_DECLINES });
    expect(run([...events, "incline", "incline"]).degraded).toBe(true);
  });

  it("returns the same object when nothing changes, so routine inclines do not re-render", () => {
    expect(nextAdaptive(INITIAL_ADAPTIVE, "incline")).toBe(INITIAL_ADAPTIVE);
    const down = nextAdaptive(INITIAL_ADAPTIVE, "decline");
    expect(nextAdaptive(down, "decline")).toBe(down);
  });

  it.each([
    "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (LLVM 10.0.0) (0x0000C0DE)), SwiftShader driver)",
    "llvmpipe (LLVM 15.0.7, 256 bits)",
    "ANGLE (Microsoft, Microsoft Basic Render Driver Direct3D11 vs_5_0 ps_5_0)",
    "Apple Software Renderer",
  ])("a software renderer starts on the base path and never climbs out: %s", (renderer) => {
    // Regression: one full-path frame takes ~5 s on SwiftShader, which froze the page until the monitor reacted.
    const start = initialAdaptive(renderer);
    expect(start.degraded).toBe(true);
    expect(run(["incline", "incline", "incline"], start).degraded).toBe(true);
  });

  it.each([
    "ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)",
    "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0)",
    "ANGLE (Intel, Intel(R) Iris(R) Xe Graphics Direct3D11 vs_5_0 ps_5_0)",
    null,
  ])("a real or unknown renderer starts normally and is left to the monitor: %s", (renderer) => {
    expect(initialAdaptive(renderer)).toBe(INITIAL_ADAPTIVE);
  });
});

describe("isSoftwareRenderer", () => {
  it("tells software renderers from real GPUs, and does not guess when the name is unknown", () => {
    expect(isSoftwareRenderer("ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (LLVM 10.0.0) (0x0000C0DE)), SwiftShader driver)")).toBe(true);
    expect(isSoftwareRenderer("ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)")).toBe(false);
    expect(isSoftwareRenderer(null)).toBe(false);
  });
});

describe("renderProfile: what each quality draws", () => {
  const down = { degraded: true, declines: MAX_DECLINES };

  it("Smooth is fixed: the same light profile whatever the performance monitor says (no flip-flop)", () => {
    const a = renderProfile("smooth", INITIAL_ADAPTIVE, 0.75);
    expect(renderProfile("smooth", down, 0.75)).toEqual(a);
    expect(a).toMatchObject({ smooth: true, degraded: false, dpr: 0.75, liteFigures: true, liteLinks: true, figureDrive: SMOOTH_FIGURE_DRIVE });
    expect(SMOOTH_DPR).toBeLessThan(1);
    // The selected, followed and story figures are driven every frame by PersonFigure itself; Smooth holds the rest longer.
    expect(SMOOTH_FIGURE_DRIVE.hold).toBeGreaterThan(8);
  });

  it("only auto adapts; an explicit choice stays as chosen", () => {
    expect(renderProfile("auto", INITIAL_ADAPTIVE)).toMatchObject({ degraded: false, dpr: [1, 2], liteFigures: false, figureDrive: null });
    expect(renderProfile("auto", down)).toMatchObject({ degraded: true, dpr: 1, liteFigures: true });
    expect(renderProfile("high", down)).toMatchObject({ degraded: false, dpr: [1, 2], liteFigures: false });
    expect(renderProfile("balanced", INITIAL_ADAPTIVE).dpr).toEqual([1, 1.5]);
    expect(renderProfile("low", INITIAL_ADAPTIVE)).toMatchObject({ dpr: 1, liteFigures: true, contactShadows: false });
  });
});
