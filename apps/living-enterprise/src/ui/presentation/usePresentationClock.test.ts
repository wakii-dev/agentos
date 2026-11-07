import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { DEFAULT_SPEED } from "@/engine/store";
import { SCENES, type SceneBeat } from "./script";
import { dueBeats } from "./usePresentationClock";

const beats: SceneBeat[] = [{ atSec: 5, run() {} }, { atSec: 10, run() {} }];

describe("dueBeats", () => {
  it("fires each beat once, when its time comes", () => {
    expect(dueBeats(beats, 4.9, new Set())).toEqual([]);
    expect(dueBeats(beats, 5, new Set())).toEqual([0]);
    expect(dueBeats(beats, 11, new Set([0]))).toEqual([1]);
    expect(dueBeats(beats, 11, new Set([0, 1]))).toEqual([]);
  });
  it("catches up after a stalled frame", () => {
    expect(dueBeats(beats, 30, new Set())).toEqual([0, 1]);
  });
});

describe("the script", () => {
  it("never sets a faster clock: only DEFAULT_SPEED, and beats land inside their scene", () => {
    const source = readFileSync(resolve(process.cwd(), "src/ui/presentation/script.ts"), "utf8");
    const speeds = source.match(/setSpeed\([^)]*\)/g) ?? [];
    expect(speeds.length).toBeGreaterThan(0);
    for (const s of speeds) expect(s).toBe("setSpeed(DEFAULT_SPEED)");
    expect(DEFAULT_SPEED).toBeLessThanOrEqual(4);
    for (const scene of SCENES) for (const b of scene.beats ?? []) expect(b.atSec).toBeLessThan(scene.end - scene.start);
  });
  it("keeps the five acts in order, adding up to three minutes", () => {
    expect(SCENES.map((s) => s.id)).toEqual(["reveal", "team", "mission", "value", "time-travel"]);
    expect(SCENES[SCENES.length - 1].end).toBe(180);
    SCENES.forEach((s, i) => { if (i > 0) expect(s.start).toBe(SCENES[i - 1].end); });
  });
});
