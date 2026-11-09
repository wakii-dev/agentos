/**
 * The company must not look empty (R3 DENSITY, owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều"): at the tower-section
 * camera, every floor has at least 70 % of the floor area the frame shows under people, furniture or a workplace zone's
 * felt rug; a decorative stone inlay (the lobby) never counts (density-2). Each floor preset frames the occupied part of its
 * floor. Computed from the geometry the scene draws (the preset pose, the stage's lens, the roster's seats, the plan's
 * fixtures and zones), not from a screenshot; the blind read of the captures is the other half (tmp/le-density2/).
 */
import { describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_LOBBY_STAFF } from "@/demo/lobby";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { FLOORS, floorOf, type FloorIndex } from "@/engine/levels";
import { PRESET_POSE } from "@/engine/presets";
import { STAGE_FOV_DEG } from "../cameraShots";
import { floorObstacles } from "../floorplan";
import { buildPods } from "../pods";
import { DENSITY_MIN, floorCoverage, frameLanding, seenFromSection, zoneCovers, type Covers, type View } from "./density";
import { SECTION_Z } from "./plan";
import { ZONE_FIXTURES, zonesOn } from "./zones";

const people = [...DEMO_WORKERS, ...DEMO_HUMANS, ...DEMO_LOBBY_STAFF];
const pods = buildPods(people, DEPARTMENTS);

const viewAt = (w: number, h: number): View => ({ position: PRESET_POSE["tower-section"].position, target: PRESET_POSE["tower-section"].target, fovDeg: STAGE_FOV_DEG, aspect: w / h });

function coversOf(floor: FloorIndex): Covers {
  return {
    pods: pods.filter((p) => floorOf(p.lead.workstation.position[1]) === floor).map((p) => p.rect),
    boxes: floorObstacles(people, DEPARTMENTS, floor),
    zones: zonesOn(floor),
  };
}

describe.each([[1440, 900], [1280, 720]])("floor density at the tower-section camera, %ix%i", (w, h) => {
  const view = viewAt(w, h);

  it.each(FLOORS.map((f) => [f] as const))(`floor %i: at least ${DENSITY_MIN * 100} % of the visible floor lies under people, furniture or a zone`, (floor) => {
    const c = floorCoverage(view, floor, coversOf(floor));
    expect(c.seen, "the frame shows this floor").toBeGreaterThan(200);
    expect(c.share, `${c.covered} of ${c.seen} cells`).toBeGreaterThanOrEqual(DENSITY_MIN);
  });
});

describe("the measure itself", () => {
  const view = viewAt(1440, 900);

  it("never counts a decorative inlay: the lobby's stone alone reads 0, the same rectangle as a felt rug reads 1", () => {
    const lobby = zonesOn(0).filter((z) => z.kind === "lobby");
    expect(lobby.length).toBeGreaterThan(0);
    expect(lobby.every((z) => !zoneCovers(z))).toBe(true);
    const all: Covers = { pods: [], boxes: [], zones: [{ kind: "lobby", x: 0, z: 0, w: 200, d: 200 }] };
    expect(floorCoverage(view, 0, all).share).toBe(0);
    expect(floorCoverage(view, 0, { ...all, zones: [{ kind: "lounge", x: 0, z: 0, w: 200, d: 200 }] }).share).toBe(1);
  });

  it("floor 0 stays over the bar with the lobby's furniture, its inlay not counted, and falls under it without the lobby's own pieces", () => {
    const c = coversOf(0);
    expect(floorCoverage(view, 0, c).share).toBeGreaterThanOrEqual(DENSITY_MIN);
    // Take away what the lobby templates put on the stone (zones.ts lobbyHall, lobbyWing): the floor is bare again.
    const lobbyRects = zonesOn(0).filter((z) => z.kind === "lobby");
    const inLobby = (b: { x: number; z: number }) => lobbyRects.some((z) => Math.abs(b.x - z.x) <= z.w / 2 && Math.abs(b.z - z.z) <= z.d / 2);
    const lobbyPieces = ZONE_FIXTURES.filter((f) => f.floor === 0 && inLobby(f));
    const bare = { ...c, boxes: c.boxes.filter((b) => !lobbyPieces.some((f) => Math.abs(b.x - f.x) < 1e-6 && Math.abs(b.z - f.z) < 1e-6)) };
    expect(lobbyPieces.length).toBeGreaterThan(10);
    expect(bare.boxes.length).toBe(c.boxes.length - lobbyPieces.length);
    expect(floorCoverage(view, 0, bare).share).toBeLessThan(DENSITY_MIN);
  });

  it("reads 0 on bare floor and 1 where everything is covered", () => {
    for (const f of FLOORS) {
      expect(floorCoverage(view, f, { pods: [], boxes: [], zones: [] }).share).toBe(0);
      expect(floorCoverage(view, f, { pods: [{ x: 0, z: 0, w: 200, d: 200 }], boxes: [], zones: [] }).share).toBe(1);
    }
  });

  it("sees upper floors only behind the section line, and the ground floor all the way to the front", () => {
    expect(seenFromSection(view, 2, 0, SECTION_Z + 1)).toBe(false);
    expect(seenFromSection(view, 1, 0, SECTION_Z + 1)).toBe(false);
    expect(seenFromSection(view, 0, 0, SECTION_Z + 6)).toBe(true);
    expect(seenFromSection(view, 2, 0, -8)).toBe(true);
  });

  it("hides the part of a lower floor that the slab above covers, as the section shows it", () => {
    // Deep into floor 0, the sight line from the street meets floor 1's slab before the cut: that floor is not seen there.
    const deepSeen = [-19, -15, -10].filter((z) => seenFromSection(view, 0, 0, z));
    expect(deepSeen.length).toBeLessThan(3);
    // Straight in front of the cut it is seen.
    expect(seenFromSection(view, 0, 0, SECTION_Z - 0.5)).toBe(true);
  });

  it("an extra pod on a bare floor raises the share (it measures what is there)", () => {
    const bare: Covers = { pods: [], boxes: [], zones: [] };
    const one = floorCoverage(view, 0, { ...bare, pods: [{ x: 5, z: 2, w: 8, d: 7 }] });
    expect(one.share).toBeGreaterThan(0);
    expect(one.share).toBeLessThan(0.2);
  });
});

/**
 * The floor presets (density-2 review: they framed about half bare floor, and floor 0's put the tower's facade in the
 * bottom-left corner): each frames the occupied part of its floor. defaultFrame.test.ts holds every pod in the clear stage.
 */
describe.each(FLOORS.map((f) => [f] as const))("floor preset floor-%i", (floor) => {
  const pose = PRESET_POSE[`floor-${floor}`];
  const at = (w: number, h: number): View => ({ position: pose.position, target: pose.target, fovDeg: STAGE_FOV_DEG, aspect: w / h });

  it.each([[1440, 900], [1280, 720]])(`at %ix%i: at least ${DENSITY_MIN * 100} % of the floor in frame is occupied, and the floor fills most of the frame`, (w, h) => {
    const c = floorCoverage(at(w, h), floor, coversOf(floor), "floor");
    expect(c.seen).toBeGreaterThan(1000);
    expect(c.share, `${c.covered} of ${c.seen} cells`).toBeGreaterThanOrEqual(DENSITY_MIN);
    expect(frameLanding(at(w, h), floor).plate).toBeGreaterThanOrEqual(0.6);
  });

  it.each([[1440, 900], [1280, 720]])("at %ix%i: the facade below the floor never shows in the foreground, nor much of the atrium's void", (w, h) => {
    const corner = frameLanding(at(w, h), floor, [0, 2 / 3, 1 / 3, 1]);
    expect(corner.past, "bottom-left third of the frame past the plate's edge").toBe(0);
    expect(corner.plate).toBeGreaterThanOrEqual(0.6);
    // The bottom edge lands on the floor itself, and next to nothing of the frame passes the plate's edges.
    expect(frameLanding(at(w, h), floor, [0, 0.97, 1, 1]).past).toBe(0);
    expect(frameLanding(at(w, h), floor).past, "frame past the plate's edge").toBeLessThanOrEqual(0.08);
    // Gate 6B round 2b: a floor preset over the stair's void reads as a hole in the floor; the void stays a sliver of the frame.
    expect(frameLanding(at(w, h), floor).opening, "frame on the atrium's void").toBeLessThanOrEqual(0.05);
  });
});
