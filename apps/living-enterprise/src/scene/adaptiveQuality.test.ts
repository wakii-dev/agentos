import { describe, expect, it } from "vitest";
import {
  AUTO_MIN_DPR, DEGRADE_BELOW_FPS, HIGH_MIN_DPR, MAX_DPR, SETTLE_GOAL_FPS, SETTLE_WARMUP_MS, SETTLE_WINDOW_MS, SMOOTH_FIGURE_DRIVE, SMOOTH_MIN_DPR,
  dprForFps, fpsAt, initialSettled, isSoftwareRenderer, nativeDpr, renderProfile, settle, settleStep, settles, startSettle,
} from "./adaptiveQuality";

describe("isSoftwareRenderer", () => {
  it("tells software renderers from real GPUs, and does not guess when the name is unknown", () => {
    expect(isSoftwareRenderer("ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (LLVM 10.0.0) (0x0000C0DE)), SwiftShader driver)")).toBe(true);
    expect(isSoftwareRenderer("ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)")).toBe(false);
    expect(isSoftwareRenderer(null)).toBe(false);
  });
});

describe("initialSettled", () => {
  it.each([
    "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (LLVM 10.0.0) (0x0000C0DE)), SwiftShader driver)",
    "llvmpipe (LLVM 15.0.7, 256 bits)",
    "ANGLE (Microsoft, Microsoft Basic Render Driver Direct3D11 vs_5_0 ps_5_0)",
    "Apple Software Renderer",
  ])("a software renderer starts on the base path and never measures: %s", (renderer) => {
    // Regression: one full-path frame takes ~5 s on SwiftShader, which froze the page until the monitor reacted.
    expect(initialSettled("auto", renderer)).toEqual({ dpr: 1, degraded: true });
    expect(initialSettled("smooth", renderer)).toEqual({ dpr: SMOOTH_MIN_DPR, degraded: true });
  });

  it.each([
    "ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)",
    "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0)",
    "ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0)",
    null,
  ])("a real or unknown renderer is measured, never judged by its name: %s", (renderer) => {
    expect(initialSettled("auto", renderer)).toBeNull();
    expect(initialSettled("smooth", renderer)).toBeNull();
  });
});

describe("nativeDpr: the scene starts from the screen's real pixel ratio", () => {
  it.each([[1, 1], [1.25, 1.25], [2, 2], [3, MAX_DPR], [0.9, 1], [undefined, 1], [0, 1]])("devicePixelRatio %s → %s", (dpr, want) => {
    expect(nativeDpr(dpr)).toBe(want);
  });
});

describe("settle: one decision from one measured frame rate", () => {
  it("a machine that holds its frame rate keeps the screen's own pixels and every effect", () => {
    expect(settle("auto", 2, 60)).toEqual({ dpr: 2, degraded: false });
    expect(settle("smooth", 2, 60)).toEqual({ dpr: 2, degraded: false });
    expect(settle("auto", 1, 59)).toEqual({ dpr: 1, degraded: false });
  });

  it("Retina Smooth is drawn close to native, not scaled up from a quarter of the pixels", () => {
    // Regression (owner 2026-11-08, Apple M2): Smooth drew 0.75 CSS px on a 2x screen, 37.5 % of the device pixels per axis.
    expect(settle("smooth", 2, 60).dpr).toBe(2);
    expect(settle("smooth", 2, 50).dpr).toBeGreaterThanOrEqual(1.7);
  });

  it("a Retina machine near the old bound settles on a sharper ratio than the old degraded path, keeping every effect", () => {
    // The M2 at 2x with AO, bloom and reflections: ~41 fps under load (crisp handoff, fps-probe --dpr 2).
    const s = settle("auto", 2, 41);
    expect(s.degraded).toBe(false);
    expect(s.dpr).toBeGreaterThan(1.4);
    expect(s.dpr).toBeLessThan(2);
    expect(fpsAt(41, 2, s.dpr)).toBeGreaterThanOrEqual(SETTLE_GOAL_FPS);
  });

  it("Smooth on an Intel UHD 630 at 1x lands where it was tuned (≥ 45 fps), or sharper when the machine allows", () => {
    expect(settle("smooth", 1, 33)).toEqual({ dpr: SMOOTH_MIN_DPR, degraded: false });
    const mid = settle("smooth", 1, 48).dpr;
    expect(mid).toBeGreaterThan(SMOOTH_MIN_DPR);
    expect(mid).toBeLessThan(1);
    // Never under the tuned share, whatever the machine.
    expect(settle("smooth", 1, 5).dpr).toBe(SMOOTH_MIN_DPR);
    expect(settle("smooth", 2, 5).dpr).toBe(SMOOTH_MIN_DPR);
  });

  it("auto takes the cheaper path only when even one pixel per CSS pixel is expected under the bound; Smooth never does", () => {
    expect(settle("auto", 1, 33)).toEqual({ dpr: AUTO_MIN_DPR, degraded: true });
    expect(settle("auto", 2, 12)).toEqual({ dpr: AUTO_MIN_DPR, degraded: true });
    expect(fpsAt(12, 2, AUTO_MIN_DPR)).toBeLessThan(DEGRADE_BELOW_FPS);
    expect(settle("smooth", 1, 10).degraded).toBe(false);
  });

  it("an explicit choice is not measured and stays as chosen", () => {
    for (const q of ["balanced", "low"] as const) {
      expect(settles(q)).toBe(false);
      expect(settle(q, 2, 10)).toEqual({ dpr: 2, degraded: false });
    }
  });

  // final-fix (full gate, M2 Retina): High at the screen's 2× ran 35–40 fps; it settles its resolution once, never its look.
  it("High settles its resolution once, like auto, never under 1 px per CSS px and never the cheaper path", () => {
    expect(settles("high")).toBe(true);
    const s = settle("high", 2, 40);
    expect(s.degraded).toBe(false);
    expect(s.dpr).toBeLessThan(2);
    expect(s.dpr).toBeGreaterThanOrEqual(HIGH_MIN_DPR);
    expect(fpsAt(40, 2, s.dpr)).toBeGreaterThanOrEqual(SETTLE_GOAL_FPS - 1);
    expect(settle("high", 2, 12)).toEqual({ dpr: HIGH_MIN_DPR, degraded: false });
    // A machine that holds the goal keeps the screen's own pixels.
    expect(settle("high", 2, 60)).toEqual({ dpr: 2, degraded: false });
    expect(settle("high", 1, 30)).toEqual({ dpr: 1, degraded: false });
  });

  it("the model: fewer pixels, more frames, and only the fill share of the frame shrinks", () => {
    expect(fpsAt(40, 2, 2)).toBe(40);
    expect(fpsAt(40, 2, 1)).toBeCloseTo(40 / 0.475, 6);
    expect(dprForFps(60, 2)).toBe(2);
    expect(fpsAt(41, 2, dprForFps(41, 2))).toBeCloseTo(SETTLE_GOAL_FPS, 6);
    expect(dprForFps(10, 2)).toBe(0);
  });
});

describe("settleStep: the measurement gives its frame rate once", () => {
  const frames = (ms: number, frameMs: (i: number) => number) => {
    let run = startSettle(0);
    const rates: number[] = [];
    for (let t = 0, i = 0; t < ms; i++) { const dt = frameMs(i); t += dt; const s = settleStep(run, t, dt); run = s.run; if (s.fps !== null) rates.push(s.fps); }
    return rates;
  };

  it("one rate per run, however long the frames go on (no second decision, no climb back)", () => {
    expect(frames(60_000, () => 16.7)).toHaveLength(1);
  });

  it("skips the warm-up (shader compiles) and reads the window's median, so one hitch does not move it", () => {
    const rates = frames(SETTLE_WARMUP_MS + SETTLE_WINDOW_MS + 500, (i) => (i < 50 ? 30 : i === 120 ? 600 : 20));
    expect(rates).toHaveLength(1);
    expect(rates[0]).toBeCloseTo(50, 6);
  });
});

describe("renderProfile: what each quality draws", () => {
  it("Smooth keeps its fixed light profile; only its ratio is settled (the screen's own while it measures)", () => {
    const measuring = renderProfile("smooth", null, 2, null);
    expect(measuring).toMatchObject({ smooth: true, degraded: false, dpr: 2, liteFigures: true, liteLinks: true, figureDrive: SMOOTH_FIGURE_DRIVE });
    expect(renderProfile("smooth", { dpr: 1.6, degraded: false }, 2, null)).toEqual({ ...measuring, dpr: 1.6 });
    // A DEV probe may pin the ratio.
    expect(renderProfile("smooth", { dpr: 1.6, degraded: false }, 2, 0.75).dpr).toBe(0.75);
    // The selected, followed and story figures are driven every frame by PersonFigure itself; Smooth holds the rest longer.
    expect(SMOOTH_FIGURE_DRIVE.hold).toBeGreaterThan(8);
  });

  it("auto draws the screen's own pixels while it measures, then what it settled at", () => {
    expect(renderProfile("auto", null, 2, null)).toMatchObject({ degraded: false, dpr: 2, liteFigures: false, figureDrive: null });
    expect(renderProfile("auto", { dpr: 1.6, degraded: false }, 2, null)).toMatchObject({ degraded: false, dpr: 1.6, liteFigures: false });
    expect(renderProfile("auto", { dpr: 1, degraded: true }, 2, null)).toMatchObject({ degraded: true, dpr: 1, liteFigures: true, liteLinks: true });
  });

  it("High draws the screen's own pixels while it measures, then what it settled at, always on the full path", () => {
    expect(renderProfile("high", null, 2, null)).toMatchObject({ degraded: false, dpr: 2, liteFigures: false, liteLinks: false, contactShadows: true });
    expect(renderProfile("high", { dpr: 1.55, degraded: true }, 2, null)).toMatchObject({ degraded: false, dpr: 1.55, liteFigures: false });
  });

  it("an explicit choice stays as chosen", () => {
    expect(renderProfile("balanced", null, 2, null).dpr).toEqual([1, 1.5]);
    expect(renderProfile("low", null, 2, null)).toMatchObject({ dpr: 1, liteFigures: true, contactShadows: false });
  });
});
