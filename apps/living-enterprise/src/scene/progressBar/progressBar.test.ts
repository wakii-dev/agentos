// @vitest-environment node
/**
 * The progress bar over a digital worker at work (rings slice, owner 2026-11-08): who has one, what fills it (the real
 * step on the mission clock, never an invented share), how big it is drawn, and which few are drawn at once.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { WORKER_STATES } from "@/domain/types";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { floorOf } from "@/engine/levels";
import { HERO_PODS, PRESET_FLOOR, PRESET_POSE } from "@/engine/presets";
import { HEAD_Y } from "../anchors";
import { BREATH_MIN_S } from "../life/calmLight";
import { stepSpans } from "../automation/station";
import {
  BAR_GAP_M, BAR_GAP_PX, BAR_H_M, BAR_MAX_H_PX, BAR_MAX_W_PX, BAR_MIN_DEVICE_PX, BAR_MIN_H_PX, BAR_MIN_W_PX, BAR_W_M, HEAD_TOP_M, IN_RANGE_NEW, MAX_BARS, SWEEP_S, TAG_CLEAR_PX, TAG_FOOT_M,
  barFill, barInRange, barRaise, barRect, barSize, barWanted, behindOwnMonitor, behindSlab, monitorCorners, overMonitor, pickBars, raiseClear, underTag, type BarCandidate,
} from "./progressBar";
import { barFillColor, contrastRatio, INDETERMINATE_HALF, progressBarMaterial, RIM_LIGHT, TRACK_ALPHA, TRACK_HEX } from "./progressBarMaterial";

/** Metres per screen (CSS) pixel at `d` metres, for a 48° view on a stage 900 px tall (figureShaderLed.cameraPixel × dpr). */
const mpp = (d: number) => (2 * Math.tan(THREE.MathUtils.degToRad(24)) * d) / 900;

describe("who has a bar", () => {
  it("is a digital worker while it processes (WORKING, COLLABORATING), and nobody else, in no other state", () => {
    const w = DEMO_WORKERS[0];
    for (const st of WORKER_STATES) expect(barWanted(w, st), st).toBe(st === "WORKING" || st === "COLLABORATING");
    for (const h of DEMO_HUMANS.slice(0, 3)) for (const st of WORKER_STATES) expect(barWanted(h, st), `${h.id} ${st}`).toBe(false);
  });
});

describe("what fills it", () => {
  const m = DEMO_MISSIONS[0];
  const spans = stepSpans(m);
  // Every step of the mission, from its own events: start (started / retried) to its end (completed / failed).
  const steps = m.steps.map((st) => {
    const start = m.events.find((e) => (e.type === "step.started" || e.type === "step.retried") && e.stepId === st.id)?.t;
    const end = m.events.find((e) => (e.type === "step.completed" || e.type === "step.failed") && e.stepId === st.id)?.t ?? m.durationMs;
    return { worker: st.workerId, start, end };
  }).filter((x): x is { worker: string; start: number; end: number } => x.start !== undefined && x.end > x.start);

  it("is the real share of the worker's own step on the mission clock, so it pauses and scrubs with the mission", () => {
    expect(steps.length).toBeGreaterThan(2);
    for (const st of steps) {
      for (const k of [0, 0.25, 0.5, 0.9]) {
        const t = st.start + (st.end - st.start) * k;
        // Only where that worker has no other step running at the same moment (a retried step, a parallel run).
        if (steps.some((o) => o !== st && o.worker === st.worker && t >= o.start && t < o.end)) continue;
        expect(barFill("demo", spans, st.worker, t), `${st.worker} at ${t}`).toBeCloseTo(k, 6);
      }
    }
    // A function of the mission time only: the same moment shows the same share, whatever came before (scrubbing).
    const st = steps[1];
    const t = (st.start + st.end) / 2;
    expect(barFill("demo", spans, st.worker, t)).toBe(barFill("demo", spans, st.worker, t));
  });

  it("is unknown (null: the sweep) for work outside a step of its own, and never invents a share", () => {
    const st = steps[0];
    expect(barFill("demo", spans, st.worker, st.start - 1)).toBeNull();
    expect(barFill("demo", spans, "w_not_in_the_mission", st.start)).toBeNull();
  });

  // Live Mode never fabricates a number (R-28): no run reports a share of its work, so the bar shows the sweep.
  it("in Live Mode is always unknown, even where a Demo step would give a share", () => {
    for (const st of steps) expect(barFill("live", spans, st.worker, (st.start + st.end) / 2)).toBeNull();
  });

  it("draws unknown as a slow sweep, and a known share as a fill: both in the one material", () => {
    const frag = progressBarMaterial().fragmentShader;
    expect(frag).toMatch(/vBar\.x >= 0\.0/);
    expect(frag).toMatch(/uTime \/ /);
    // Slow: one pass per SWEEP_S, no faster than the calm-light breath (far from 3 a second).
    expect(SWEEP_S).toBeGreaterThanOrEqual(BREATH_MIN_S);
  });

  // final-fix review: "pale, no visible fill". The unknown state's lit block always lies inside the track, at any moment.
  it("not known, a block of fill a third of the track long stays inside the track at every moment", () => {
    expect(INDETERMINATE_HALF * 2).toBeGreaterThanOrEqual(0.3);
    const centre = (phase: number) => 0.5 + (0.5 - INDETERMINATE_HALF) * Math.sin(2 * Math.PI * phase);
    for (let k = 0; k <= 40; k++) {
      const c = centre(k / 40);
      expect(c - INDETERMINATE_HALF).toBeGreaterThanOrEqual(-1e-9);
      expect(c + INDETERMINATE_HALF).toBeLessThanOrEqual(1 + 1e-9);
    }
    expect(progressBarMaterial().fragmentShader).toContain("INDETERMINATE_HALF");
  });
});

describe("how big it is drawn", () => {
  // Review r3-2 raised the room size from 30 × 3 cm: at 45 × 8 px the fill could not be seen. Six to one or thinner still holds.
  it("is slim at every distance: six to one or thinner, a few pixels tall, never more than 40 cm by 4.5 cm in the room", () => {
    for (let d = 0.4; d <= 60; d += 0.1) {
      const b = barSize(mpp(d));
      expect(b.w / b.h, `${d} m`).toBeGreaterThanOrEqual(6);
      expect(b.h / mpp(d), `${d} m`).toBeLessThanOrEqual(BAR_MAX_H_PX + 1e-9);
      if (d < 4) { expect(b.w).toBeLessThanOrEqual(BAR_W_M); expect(b.h).toBeLessThanOrEqual(BAR_H_M); }
    }
    expect(BAR_W_M).toBeLessThan(0.4);
    expect(BAR_H_M).toBeLessThan(0.045);
    expect(barSize(mpp(4)).alpha).toBe(1);
  });

  it("never draws thinner than 3 device pixels, nor BAR_MIN_H_PX screen pixels, at any distance where it shows, on any screen", () => {
    expect(BAR_MIN_DEVICE_PX).toBeGreaterThanOrEqual(3);
    for (const dpr of [0.5, 0.75, 1, 1.7, 2]) {
      for (let d = 0.5; d <= 120; d += 0.25) {
        const b = barSize(mpp(d), dpr);
        if (b.alpha <= 0) continue;
        const css = b.h / mpp(d);
        expect(css * dpr, `${d} m @ ${dpr}x`).toBeGreaterThanOrEqual(BAR_MIN_DEVICE_PX - 1e-9);
        expect(css, `${d} m @ ${dpr}x`).toBeGreaterThanOrEqual(BAR_MIN_H_PX - 1e-9);
      }
    }
  });

  it("holds its height at the default camera for every digital worker on its floor that the camera sees near enough, the hero pod's all", () => {
    const cam = new THREE.Vector3(...PRESET_POSE["executive-overview"].position);
    const floor = PRESET_FLOOR["executive-overview"];
    const shown = new Set<string>();
    for (const w of DEMO_WORKERS.filter((x) => floorOf(x.workstation.position[1] ?? 0) === floor)) {
      const [x, y, z] = w.workstation.position;
      const d = cam.distanceTo(new THREE.Vector3(x, (y ?? 0) + HEAD_Y[w.look.build], z));
      const b = barSize(mpp(d));
      if (b.alpha <= 0) continue;
      shown.add(w.id);
      expect(b.h / mpp(d), w.id).toBeGreaterThanOrEqual(3);
    }
    // final-fix: far off the bar is gone (it read pale and detached there); the hero group in front still has one each.
    const hero = DEMO_WORKERS.filter((w) => w.supervisorId && HERO_PODS.includes(w.supervisorId) && floorOf(w.workstation.position[1] ?? 0) === floor);
    expect(hero.length).toBeGreaterThan(1);
    for (const w of hero) expect(shown.has(w.id), `${w.id} in the hero pod can show a bar`).toBe(true);
  });

  it("fades out far away instead of shimmering: gone by 60 m at 1x, and the fade has no step", () => {
    expect(barSize(mpp(60)).alpha).toBe(0);
    let last = 1;
    for (let d = 1; d <= 80; d += 0.05) {
      const a = barSize(mpp(d)).alpha;
      expect(a).toBeLessThanOrEqual(last + 1e-12);
      expect(last - a).toBeLessThan(0.02);
      last = a;
    }
  });

  it("sits clear of the head (BAR_GAP_M, never under BAR_GAP_PX on the screen) and under the name tag at every size", () => {
    for (let d = 0.5; d <= 120; d += 0.1) {
      const b = barSize(mpp(d));
      if (b.alpha <= 0) continue;
      const gap = b.lift - b.h / 2 - HEAD_TOP_M;
      expect(gap / mpp(d), `${d} m`).toBeGreaterThanOrEqual(BAR_GAP_PX - 1e-9);
      expect(gap, `${d} m`).toBeLessThanOrEqual(Math.max(BAR_GAP_M, BAR_GAP_PX * mpp(d)) + 1e-9);
      expect(b.lift + b.h / 2, `${d} m`).toBeLessThan(TAG_FOOT_M);
    }
  });

  it("is never a big strip up close: at most BAR_MAX_W_PX × BAR_MAX_H_PX on the screen, a hand's width over the head", () => {
    for (let d = 0.4; d <= 6; d += 0.05) {
      const b = barSize(mpp(d));
      expect(b.w / mpp(d), `${d} m`).toBeLessThanOrEqual(BAR_MAX_W_PX + 1e-9);
      expect(b.h / mpp(d), `${d} m`).toBeLessThanOrEqual(BAR_MAX_H_PX + 1e-9);
      expect(b.lift - HEAD_TOP_M, `${d} m`).toBeLessThan(0.06);
    }
  });

  it("keeps to the name tag's own numbers (NameplateProjector BODY_TOP_M and PLATE_LIFT)", () => {
    const src = readFileSync(resolve(process.cwd(), "src/scene/NameplateProjector.tsx"), "utf8");
    expect(Number(/const BODY_TOP_M = ([\d.]+)/.exec(src)?.[1])).toBe(HEAD_TOP_M);
    expect(Number(/const PLATE_LIFT = ([\d.]+)/.exec(src)?.[1])).toBe(TAG_FOOT_M);
  });
});

describe("which bars are drawn (no wall of bars over the desks)", () => {
  const c = (id: string, tier: 0 | 1 | 2, dist: number, up = false): BarCandidate => ({ id, tier, dist, up });

  it("draws at most MAX_BARS", () => {
    const many = Array.from({ length: 40 }, (_, i) => c(`w${i}`, 2, i + 1));
    expect(pickBars(many).size).toBe(MAX_BARS);
    expect(pickBars(many, 3)).toEqual(new Set(["w0", "w1", "w2"]));
  });

  it("puts the person in focus first, then mission work, then the nearest", () => {
    const set = [c("near", 2, 3), c("mission", 1, 20), c("focus", 0, 40), c("near2", 2, 4)];
    expect([...pickBars(set, 2)].sort()).toEqual(["focus", "mission"]);
    expect([...pickBars(set, 3)].sort()).toEqual(["focus", "mission", "near"]);
  });

  it("keeps a bar already up against one only a little nearer, and gives way to one much nearer", () => {
    expect(pickBars([c("up", 2, 10, true), c("new", 2, 9)], 1)).toEqual(new Set(["up"]));
    expect(pickBars([c("up", 2, 10, true), c("new", 2, 5)], 1)).toEqual(new Set(["new"]));
  });

  it("is pure and stable: the same candidates in any order pick the same set, ties by id", () => {
    const set = [c("b", 2, 5), c("a", 2, 5), c("c", 2, 5)];
    expect(pickBars(set, 2)).toEqual(new Set(["a", "b"]));
    expect(pickBars([...set].reverse(), 2)).toEqual(new Set(["a", "b"]));
    expect(pickBars([], 4).size).toBe(0);
  });

  it("never stacks two bars on the stage: one overlapping a bar already picked is passed over for the next", () => {
    const at = (l: number, t: number) => ({ l, t, r: l + 30, b: t + 6 });
    const set = [{ ...c("near", 2, 5), rect: at(100, 100) }, { ...c("behind", 2, 9), rect: at(110, 102) }, { ...c("aside", 2, 12), rect: at(200, 100) }];
    expect(pickBars(set, 2)).toEqual(new Set(["near", "aside"]));
    // The one the visitor is on keeps its bar even behind someone nearer.
    expect(pickBars([set[0], { ...set[1], tier: 0 }], 2)).toEqual(new Set(["behind"]));
  });
});

describe("a bar behind a slab", () => {
  const H = 4.6;
  it("from inside the building, only the camera's own storey has bars; from outside, every storey can", () => {
    const inFloor2: [number, number, number] = [2, 2 * H + 3.6, 11.8];
    expect(behindSlab(inFloor2, 2)).toBe(false);
    expect(behindSlab(inFloor2, 1)).toBe(true);
    expect(behindSlab(inFloor2, 0)).toBe(true);
    // Just under floor 2's slab is still floor 1's storey.
    expect(behindSlab([0, 2 * H - 0.1, 0], 1)).toBe(false);
    // The tower in section, from the street; and from over the roof.
    expect(behindSlab([0, 2 * H + 3.8, 34.5], 0)).toBe(false);
    expect(behindSlab([44, 30, 44], 1)).toBe(false);
    expect(behindSlab([0, 3 * H + 1, 0], 1)).toBe(false);
  });
});

describe("a bar and the name tags", () => {
  it("steps aside for any tag over it, and only then: a tag above or beside it leaves it be", () => {
    // 30 cm × 2.6 cm at 1 cm a pixel: 30 × 2.6 px, plus TAG_CLEAR_PX round it.
    const bar = barRect(100, 50, { w: 0.3, h: 0.026 }, 0.01);
    expect(bar.r - bar.l).toBeCloseTo(30 + 2 * TAG_CLEAR_PX, 6);
    expect(underTag(bar, [])).toBe(false);
    expect(underTag(bar, [{ l: 60, r: 140, t: 10, b: 40 }])).toBe(false);
    expect(underTag(bar, [{ l: 120, r: 200, t: 30, b: 60 }])).toBe(false);
    expect(underTag(bar, [{ l: 110, r: 200, t: 30, b: 60 }])).toBe(true);
    expect(underTag(bar, [{ l: 60, r: 140, t: 10, b: 50 }])).toBe(true);
  });
});

describe("a bar over someone hidden by their own monitor", () => {
  // A seat on floor 0 at the origin, turned a quarter (the monitor is then towards +x in the world).
  const seat = { position: [0, 0, 0], rotationY: Math.PI / 2 };
  const head: [number, number, number] = [0.25, 1.31, 0];
  it("is hidden from a camera across the desk level with the screen, and shown from behind, beside or above", () => {
    // final-look: the monitor stands 6 cm lower (anchors WORKSTATION.screen.y 1.06), so a standing eye across the desk now
    // sees the head over it; the sight line through the screen itself is the one still hidden.
    expect(behindOwnMonitor([1.7, 1.0, 0], head, seat)).toBe(true);
    expect(behindOwnMonitor([1.7, 1.25, 0], head, seat)).toBe(false);
    expect(behindOwnMonitor([-1.5, 1.6, 0], head, seat)).toBe(false);
    expect(behindOwnMonitor([1.7, 1.25, 1.6], head, seat)).toBe(false);
    expect(behindOwnMonitor([12, 9, 0], head, seat)).toBe(false);
  });
});

// final-look review (2026-11-09): "nearly invisible and detached from the head". A brighter fill in the processing hue on an
// opaque dark track with a light rim, so it reads against the dusk sky and the dark glazing alike, still under the bloom.
describe("the bar reads against the dusk", () => {
  it("fills in a bright processing blue, under the bloom threshold, on an opaque dark track with a light rim", () => {
    const c = barFillColor();
    const lum = 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b;
    expect(lum).toBeGreaterThan(0.35);
    expect(lum).toBeLessThan(1.2 * 0.8);
    expect(Math.max(c.r, c.g, c.b)).toBeLessThanOrEqual(1);
    const hsl = { h: 0, s: 0, l: 0 };
    c.clone().convertLinearToSRGB().getHSL(hsl, THREE.LinearSRGBColorSpace);
    expect(hsl.h * 360).toBeGreaterThan(200);
    expect(hsl.h * 360).toBeLessThan(230);
    expect(TRACK_ALPHA).toBeGreaterThanOrEqual(0.95);
    expect(RIM_LIGHT).toBeGreaterThanOrEqual(0.25);
  });

  it("sits on the head at mid range: at most 8 px over the hair, at least 42 px wide", () => {
    for (const d of [4.5, 8, 9]) {
      const b = barSize(mpp(d));
      expect((b.lift - b.h / 2 - HEAD_TOP_M) / mpp(d), `${d} m`).toBeLessThanOrEqual(8);
      expect(b.w / mpp(d), `${d} m`).toBeGreaterThanOrEqual(42 - 1e-9);
      expect(b.alpha, `${d} m`).toBe(1);
    }
  });

  // final-fix review: further off, a bar several times its owner's head width read pale, with no fill, and floated off them.
  it("is gone where it would read no more: never wider than 2.1 times its own 26 cm, so gone by 13.5 m at 1x", () => {
    for (let d = 0.5; d <= 120; d += 0.1) {
      const b = barSize(mpp(d));
      if (b.alpha > 0) expect(b.w / BAR_W_M, `${d.toFixed(1)} m`).toBeLessThanOrEqual(2.1 + 1e-9);
    }
    expect(barSize(mpp(13.5)).alpha).toBe(0);
  });
});

// Review r3-2: "a dash or a blue pill, about 45 × 8 px, pale and semi-transparent, no visible fill". Legible, solid, or not there.
describe("the bar is legible or it is not there", () => {
  it("is at least 61 × 10 px wherever it shows", () => {
    expect(BAR_MIN_W_PX).toBeGreaterThanOrEqual(60);
    expect(BAR_MIN_H_PX).toBeGreaterThanOrEqual(10);
    for (let d = 0.5; d <= 120; d += 0.1) {
      const b = barSize(mpp(d));
      if (b.alpha <= 0) continue;
      expect(b.w / mpp(d), `${d.toFixed(1)} m`).toBeGreaterThanOrEqual(BAR_MIN_W_PX - 1e-6);
      expect(b.h / mpp(d), `${d.toFixed(1)} m`).toBeGreaterThanOrEqual(BAR_MIN_H_PX - 1e-6);
    }
  });

  it("fills in a saturated colour at a measured contrast on a fully opaque dark track", () => {
    const fill = barFillColor();
    const track = new THREE.Color(TRACK_HEX);
    expect(contrastRatio(fill, track)).toBeGreaterThanOrEqual(7);
    expect(TRACK_ALPHA).toBe(1);
    const hsv = fill.clone().convertLinearToSRGB();
    const hi = Math.max(hsv.r, hsv.g, hsv.b);
    const lo = Math.min(hsv.r, hsv.g, hsv.b);
    expect((hi - lo) / hi, "display saturation").toBeGreaterThanOrEqual(0.8);
    // Not known: the track stays dark between the moves of the block (it glowed at 28 % of the fill: the pill).
    expect(progressBarMaterial().fragmentShader).not.toContain("UNKNOWN_BASE");
  });

  it("is up only where it shows solid: a new bar waits for the full range, one already up goes well before it would fade away", () => {
    expect(barInRange(1, false)).toBe(true);
    expect(barInRange(IN_RANGE_NEW - 0.01, false)).toBe(false);
    expect(barInRange(0.7, true)).toBe(true);
    expect(barInRange(0.4, true)).toBe(false);
    expect(barInRange(0, true)).toBe(false);
  });

  it("is not drawn half transparent: the shader's alpha at rest is the bar's level alone, the range fade is not multiplied in", () => {
    const src = readFileSync(resolve(process.cwd(), "src/scene/progressBar/ProgressBars.tsx"), "utf8");
    expect(src).toContain("const level = p ? slot.level : 0;");
    expect(src).not.toMatch(/slot\.level \* p\.alpha/);
  });
});

describe("a bar and the monitors", () => {
  it("steps aside for any monitor it lies over, and only then", () => {
    const bar = barRect(100, 50, { w: 0.6, h: 0.1 }, 0.01);
    expect(overMonitor(bar, [])).toBe(false);
    expect(overMonitor(bar, [{ l: 40, r: 160, t: 58, b: 120 }])).toBe(false);
    expect(overMonitor(bar, [{ l: 40, r: 160, t: 54, b: 120 }])).toBe(true);
    expect(overMonitor(bar, [{ l: 129, r: 200, t: 0, b: 100 }])).toBe(true);
    expect(overMonitor(bar, [{ l: 132, r: 200, t: 0, b: 100 }])).toBe(false);
  });

  it("rises off a monitor by as little as it takes, stays put when clear, and steps aside when that is too far", () => {
    const bar = { l: 100, r: 160, t: 50, b: 60 };
    expect(raiseClear(bar, [])).toBe(0);
    expect(raiseClear(bar, [{ l: 170, r: 200, t: 0, b: 100 }])).toBe(0);
    expect(raiseClear(bar, [{ l: 90, r: 120, t: 52, b: 90 }])).toBe(8);
    // A second monitor over the first: it clears both, or none.
    expect(raiseClear(bar, [{ l: 90, r: 120, t: 52, b: 90 }, { l: 130, r: 150, t: 46, b: 53 }])).toBe(14);
    expect(raiseClear(bar, [{ l: 90, r: 120, t: 30, b: 90 }])).toBeNull();
    expect(raiseClear(bar, [{ l: 90, r: 120, t: 52, b: 90 }], 4)).toBeNull();
    // A monitor below, its owner's tag just above: no room between them, so the bar goes over the tag, given the reach for it.
    const room = [{ l: 90, r: 120, t: 52, b: 90 }, { l: 80, r: 200, t: 30, b: 46 }];
    expect(raiseClear(bar, room)).toBeNull();
    expect(raiseClear(bar, room, 16 + 16)).toBe(30);
  });

  it("a monitor beyond its owner costs the bar nothing: a small rise clears it, and without one the bar stays", () => {
    const bar = { l: 100, r: 160, t: 50, b: 60 };
    // Behind, its top a little under the bar's foot: a rise of 4 clears it.
    expect(barRaise(bar, [], [{ l: 90, r: 120, t: 56, b: 100 }], 16)).toBe(4);
    // Behind and tall: no small rise does it, and the bar keeps its place rather than leave.
    expect(barRaise(bar, [], [{ l: 90, r: 120, t: 0, b: 100 }], 16)).toBe(0);
    // In front and tall: it steps aside as before.
    expect(barRaise(bar, [{ l: 90, r: 120, t: 0, b: 100 }], [], 16)).toBeNull();
    // What must be cleared always is: never less than that, even when the monitor behind cannot be cleared.
    expect(barRaise(bar, [{ l: 90, r: 120, t: 52, b: 90 }], [{ l: 130, r: 150, t: 0, b: 100 }], 16)).toBe(8);
  });


  it("knows a monitor by the seat: its centre is the seat's screen, turned with the seat", () => {
    const quad = monitorCorners({ position: [10, 9.2, -3], rotationY: Math.PI / 2 });
    const mid = quad.reduce((a, p) => [a[0] + p[0] / 4, a[1] + p[1] / 4, a[2] + p[2] / 4], [0, 0, 0]);
    // Turned a quarter, the seat's +z (towards the desk) is the world's +x.
    expect(mid[0]).toBeCloseTo(10 + 0.965, 6);
    expect(mid[1]).toBeCloseTo(9.2 + 1.06, 6);
    expect(mid[2]).toBeCloseTo(-3, 6);
  });
});
