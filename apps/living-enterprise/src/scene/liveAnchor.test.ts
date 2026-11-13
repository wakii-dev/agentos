/**
 * A person's tag, bubble, progress bar and card are drawn only where their figure is (Stage 6B round 2): on a floor
 * the building draws in full, and on a cut floor only behind the section line. The floor in view is
 * the building's own rule (floorView.ts), so the default orbit view (walk store `viewFloor` null,
 * the preset's floor 2) must hide the people of floors 0 and 1 under its slab.
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { CEILING_CLEAR, floorOf, floorY, type FloorIndex } from "@/engine/levels";
import { useStore, type AppState } from "@/engine/store";
import { useWalk } from "@/engine/walkStore";
import type { CameraPreset } from "@/engine/presets";
import { checkFloors } from "./building/floorIntegrity";
import { SECTION_Z } from "./building/plan";
import { floorHidden, liveAnchor, personFloor } from "./liveAnchor";
import type { Person } from "./people";

const PEOPLE: Person[] = [...DEMO_WORKERS, ...DEMO_HUMANS];
const floorOfP = (p: Person): FloorIndex => floorOf(p.workstation.position[1] ?? 0);
const onFloor = (f: FloorIndex) => PEOPLE.filter((p) => floorOfP(p) === f);
const shownIds = () => PEOPLE.filter((p) => !floorHidden(p)).map((p) => p.id);

const initialStore = useStore.getState();
const initialWalk = useWalk.getState();

function view(preset: CameraPreset, walk: { mode?: "orbit" | "walk"; viewFloor?: FloorIndex | null } = {}): void {
  useStore.setState({ intro: "done", camera: { ...initialStore.camera, preset } } as Partial<AppState>);
  useWalk.setState({ mode: walk.mode ?? "orbit", viewFloor: walk.viewFloor ?? null });
}

beforeEach(() => { useStore.setState(initialStore, true); useWalk.setState(initialWalk, true); });
afterEach(() => { useStore.setState(initialStore, true); useWalk.setState(initialWalk, true); });

describe("liveAnchor: one floor for the figure and its markers", () => {
  it("carries each person's floor and its walking surface, the head in that storey, whatever the time", () => {
    const s = useStore.getState();
    for (const p of PEOPLE) {
      const a = liveAnchor(s, p);
      // The figure's floor tag (PersonFigure / WorkerAvatar) and the floor-hiding rule read personFloor.
      expect(a.floor, p.id).toBe(personFloor(p).floor);
      expect(a.floor, p.id).toBe(floorOfP(p));
      expect(a.floorY, p.id).toBe(floorY(a.floor));
      // The seat stands on that surface, so the halo at floorY is under the drawn figure.
      expect(p.workstation.position[1] ?? 0, p.id).toBeCloseTo(a.floorY, 6);
      expect(a.head[1], p.id).toBeGreaterThan(a.floorY + 0.8);
      expect(a.head[1], p.id).toBeLessThan(a.floorY + CEILING_CLEAR);
    }
  });

  it("a halo drawn without its floor offset is a floor-integrity violation (bounds)", () => {
    const w = PEOPLE.find((p) => floorOfP(p) === 2)!;
    const a = liveAnchor(useStore.getState(), w);
    const halo = (y: number) => ({ name: "kind-badges/kind-badges-floor-2", floor: 2, spans: 1, level: "full", visible: true, minY: y, maxY: y + 0.03 });
    const all = { focus: null, cut: false, show: { 0: "full", 1: "full", 2: "full" } } as const;
    expect(checkFloors([halo(a.floorY)], all)).toEqual([]);
    expect(checkFloors([halo(0)], all).map((v) => v.rule)).toEqual(["bounds"]);
  });
});

describe("floorHidden", () => {
  it("the roster spans every floor (else these tests prove nothing)", () => {
    for (const f of [0, 1, 2] as const) expect(onFloor(f).length, `floor ${f}`).toBeGreaterThan(0);
  });

  it("in the default orbit view, marks only the people of the floor the preset looks at", () => {
    view("executive-overview");
    expect(useWalk.getState().viewFloor).toBeNull();
    expect(shownIds().sort()).toEqual(onFloor(2).map((p) => p.id).sort());
  });

  it("on a floor preset, hides the shell floors below and the floors lifted off above", () => {
    view("floor-1");
    expect(shownIds().sort()).toEqual(onFloor(1).map((p) => p.id).sort());
  });

  it("walking, marks only the walker's own floor", () => {
    view("executive-overview", { mode: "walk", viewFloor: 0 });
    expect(shownIds().sort()).toEqual(onFloor(0).map((p) => p.id).sort());
  });

  it("in the tower in section, keeps the ground floor and the upper desks behind the section line", () => {
    view("tower-section");
    const want = PEOPLE.filter((p) => floorOfP(p) === 0 || p.workstation.position[2] < SECTION_Z).map((p) => p.id);
    expect(shownIds().sort()).toEqual(want.sort());
  });
});
