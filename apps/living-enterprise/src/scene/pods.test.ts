import { describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { buildPods, rectsOverlap, POD_REACH_M } from "./pods";

const pods = buildPods([...DEMO_WORKERS, ...DEMO_HUMANS], DEPARTMENTS);

describe("team pods", () => {
  it("has one pod per person who leads digital workers, each with at least two", () => {
    const leads = new Set(DEMO_WORKERS.map((w) => w.supervisorId));
    expect(pods.map((p) => p.id).sort()).toEqual([...leads].filter((id): id is string => !!id).sort());
    for (const p of pods) expect(p.members.length).toBeGreaterThanOrEqual(2);
  });

  it("puts every digital worker in exactly one pod", () => {
    const seen = pods.flatMap((p) => p.members.map((m) => m.id));
    expect(new Set(seen).size).toBe(seen.length);
    expect(seen.length).toBe(DEMO_WORKERS.filter((w) => w.supervisorId).length);
  });

  it("draws each pod around its lead's desk and the members near it", () => {
    for (const p of pods) {
      expect(Math.abs(p.head[0] - p.rect.x)).toBeLessThan(p.rect.w / 2);
      expect(Math.abs(p.head[1] - p.rect.z)).toBeLessThan(p.rect.d / 2);
      for (const m of p.members) {
        const near = Math.hypot(m.workstation.position[0] - p.head[0], m.workstation.position[2] - p.head[1]) <= POD_REACH_M;
        if (near) {
          expect(Math.abs(m.workstation.position[0] - p.rect.x)).toBeLessThan(p.rect.w / 2);
          expect(Math.abs(m.workstation.position[2] - p.rect.z)).toBeLessThan(p.rect.d / 2);
        }
      }
    }
  });

  // R3 DENSITY: fourteen pods on three floors cannot all have their own place in plan (the plate holds ten), so pods of different floors may
  // stand over one another, as the floors do. The heartbeat on the rims reads the pods of its own floor only (life/podGlow.ts `uPodFloor`).
  it("keeps the pods apart: no two rugs on one floor overlap", () => {
    for (let i = 0; i < pods.length; i++) for (let j = i + 1; j < pods.length; j++) {
      if (pods[i].lead.workstation.position[1] !== pods[j].lead.workstation.position[1]) continue;
      expect(rectsOverlap(pods[i].rect, pods[j].rect), `${pods[i].id} / ${pods[j].id}`).toBe(false);
    }
  });

  it("seats every member within reach of its lead, or says which are not", () => {
    const far = pods.flatMap((p) => p.members.filter((m) => Math.hypot(m.workstation.position[0] - p.head[0], m.workstation.position[2] - p.head[1]) > POD_REACH_M).map((m) => `${m.id} -> ${p.id}`));
    expect(far).toEqual([]);
  });
});
