/**
 * Round 3, S9 + S10: no ring, pool or emblem on an empty chair or over empty air. A marker is drawn
 * at its owner's live position, or at the desk only while the owner sits there; the follow marker
 * exists once. Checked over every demo mission, sampled through its whole run.
 */
import { readdirSync, readFileSync } from "node:fs";
import { basename, join } from "node:path";
import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEPARTMENTS } from "@/demo/departments";
import { useStore } from "@/engine/store";
import { computeEncounters, poseAt } from "./encounters";
import { deskMarkerShown, inFocus, MARKER_MAX_OFFSET_M } from "./markerRules";

const PEOPLE = [...DEMO_WORKERS, ...DEMO_HUMANS];
const SRC = join(__dirname, "..");
const STEP_MS = 250;

function sources(dir: string): { path: string; text: string }[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name);
    if (e.isDirectory()) return sources(p);
    return /\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name) ? [{ path: p, text: readFileSync(p, "utf8") }] : [];
  });
}

describe.each(DEMO_MISSIONS.map((m) => [m.id, m] as const))("markers in %s", (_id, mission) => {
  const schedule = computeEncounters(mission, PEOPLE, DEPARTMENTS);
  it(`never shows a desk marker further than ${MARKER_MAX_OFFSET_M} m from its owner`, () => {
    const off: string[] = [];
    for (let t = 0; t <= mission.durationMs; t += STEP_MS) {
      for (const p of PEOPLE) {
        if (!schedule.seats.has(p.id)) continue;
        for (const reduced of [false, true]) {
          const pose = poseAt(schedule, p.id, t, reduced);
          if (!deskMarkerShown(p, pose)) continue;
          const d = Math.hypot(pose.x - p.workstation.position[0], pose.z - p.workstation.position[2]);
          if (d > MARKER_MAX_OFFSET_M) off.push(`${p.id} at ${t} ms: ${d.toFixed(2)} m`);
        }
      }
    }
    expect(off.slice(0, 5)).toEqual([]);
  });

  it("hides the desk marker whenever the owner has walked off", () => {
    let away = 0;
    for (let t = 0; t <= mission.durationMs; t += STEP_MS) {
      for (const p of PEOPLE) {
        if (!schedule.seats.has(p.id)) continue;
        const pose = poseAt(schedule, p.id, t);
        const d = Math.hypot(pose.x - p.workstation.position[0], pose.z - p.workstation.position[2]);
        if (d > MARKER_MAX_OFFSET_M) { away++; expect(deskMarkerShown(p, pose), `${p.id} at ${t} ms`).toBe(false); }
      }
    }
    // The schedule does make people get up; otherwise this test proves nothing.
    if (schedule.encounters.some((e) => e.kind === "walk" || e.kind === "meet")) expect(away).toBeGreaterThan(0);
  });
});

describe("marker producers", () => {
  const files = sources(SRC);

  it("mounts the follow marker exactly once", () => {
    const n = files.reduce((acc, f) => acc + (f.text.match(/<FollowMarker\b/g)?.length ?? 0), 0);
    expect(n).toBe(1);
  });

  it("anchors every floor ring to a person's live position (liveAnchor / markerRules) or to the moving figure", () => {
    // WorkerAvatar's landing pulse sits inside the figure's own moving group, so it travels with them.
    const MOVES_WITH_FIGURE = new Set(["WorkerAvatar.tsx"]);
    const loose = files
      .filter((f) => f.text.includes("geo.ring("))
      // basename, not split("/"): on Windows the path separator is a backslash.
      .filter((f) => !MOVES_WITH_FIGURE.has(basename(f.path)))
      .filter((f) => !/from "\.\/(liveAnchor|markerRules)"/.test(f.text))
      .map((f) => f.path);
    expect(loose).toEqual([]);
  });
});

describe("who carries a floor ring (Gate 6B blind review: a ring under every desk read as clutter)", () => {
  it("rings only the person in focus or in the story: hovered, selected or followed, nobody by default", () => {
    const s = useStore.getState();
    const everyone = [...s.workers.map((w) => w.id), ...s.humans.map((h) => h.id)];
    expect(everyone.length).toBeGreaterThan(0);
    expect(everyone.filter((id) => inFocus(s, id, null))).toEqual([]);
    const id = everyone[0];
    expect(inFocus({ ...s, hoveredWorkerId: id }, id, null)).toBe(true);
    expect(inFocus({ ...s, selectedWorkerId: id }, id, null)).toBe(true);
    expect(inFocus(s, id, id)).toBe(true);
    expect(inFocus({ ...s, selectedWorkerId: id }, everyone[1], null)).toBe(false);
  });
});
