/**
 * Floor density in a real browser (R3 DENSITY, owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều" — at a glance the three
 * floors look empty; density-2 review round). Two kinds of view:
 *
 *   1. The tower in section, the cut-away overview that shows all three floors at once. Every floor has at least
 *      DENSITY_MIN (70 %) of the floor area the live camera sees under something. Definition (src/scene/building/density.ts,
 *      the one measure the unit test src/scene/building/density.test.ts uses with the preset pose): sample the floor plane of
 *      one storey on a 0.5 m grid, keep the samples the camera sees (inside the frame; upper floors only behind the section
 *      line, where the building draws them; a lower floor only along sight lines that pass under the slab above; never the
 *      atrium's void), and count a sample covered when it lies on a team pod's rug, on a workplace zone's felt rug
 *      (building/zones.ts), or within 0.5 m (half a walking lane) of a desk, a chair, a fixture, a column or a plant. The
 *      lobby's stone inlay is floor, never cover. Here the pose is the camera's own, read from the page after it settles, and
 *      the roster is the store's, so the number is the frame the executive sees. The share without any zone rug (furniture
 *      and people only) is logged beside it, not gated. With the office idle (t = 0) every floor has colleagues in one of its
 *      glass meeting rooms (src/demo/meetings.ts) and the lobby has visitors waiting on its sofas (src/demo/lobby.ts).
 *   2. Each floor preset (floor-0, floor-1, floor-2), the floors above lifted off: at least DENSITY_MIN of the floor in frame
 *      is occupied, the floor fills at least 60 % of the frame, the tower's facade below the floor (rays past the plate's
 *      front or sides) shows nowhere in the bottom-left corner and in at most 8 % of the frame, and the atrium's void in at
 *      most 5 % (density.ts frameLanding; the same bars as density.test.ts).
 *
 * Captures of every view at each size are written to test-results/density/ (or LE_DENSITY_SHOTS, a folder that outlives the next
 * Playwright run, which empties test-results/) for the blind visual read.
 */
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { enter } from "./helpers/shell";

interface FloorRow { floor: number; seen: number; covered: number; share: number; furnitureOnly: number; plate: number; past: number; opening: number; cornerPast: number }
interface Reading { min: number; aspect: number; fov: number; position: number[]; rows: FloorRow[] }

/** Until the camera stops moving: the rig eases into a preset over a second or two. */
async function settle(page: Page): Promise<void> {
  let last = "";
  await expect.poll(async () => {
    const now = await page.evaluate(() => window.__livingEnterpriseCamera!.position.toArray().map((v) => v.toFixed(3)).join(","));
    const still = now === last;
    last = now;
    return still;
  }, { timeout: 30_000, intervals: [400] }).toBe(true);
}

async function preset(page: Page, p: string): Promise<void> {
  await expect.poll(() => page.evaluate((name) => {
    const s = window.__livingEnterpriseStore!.getState();
    if (s.camera.preset !== name) s.setCameraPreset(name as never);
    return window.__livingEnterpriseStore!.getState().camera.preset;
  }, p), { timeout: 30_000 }).toBe(p);
  await settle(page);
}

/** Coverage of the given floors from the live camera, with the scene's own modules (the dev server serves them by path). */
function measure(page: Page, floors: number[], sight: "section" | "floor"): Promise<Reading> {
  return page.evaluate(async ({ floors, sight }) => {
    const load = (p: string) => import(/* @vite-ignore */ p);
    const [density, zones, floorplan, pods] = await Promise.all([
      load("/src/scene/building/density.ts"), load("/src/scene/building/zones.ts"), load("/src/scene/floorplan.ts"), load("/src/scene/pods.ts"),
    ]);
    const cam = window.__livingEnterpriseCamera as unknown as { fov: number; aspect: number; matrixWorld: { elements: number[] } };
    const e = cam.matrixWorld.elements;
    const position = [e[12], e[13], e[14]];
    // The camera looks down its local −z.
    const target = [position[0] - e[8] * 10, position[1] - e[9] * 10, position[2] - e[10] * 10];
    const s = window.__livingEnterpriseStore!.getState();
    const people = [...s.workers, ...s.humans];
    const all = pods.buildPods(people, s.departments) as { lead: { workstation: { position: number[] } }; rect: unknown }[];
    const view = { position, target, fovDeg: cam.fov, aspect: cam.aspect };
    const rows = floors.map((floor) => {
      const covers = {
        pods: all.filter((p) => floorplan.floorOfSeat(p.lead) === floor).map((p) => p.rect),
        boxes: floorplan.floorObstacles(people, s.departments, floor),
        zones: zones.zonesOn(floor),
      };
      const c = density.floorCoverage(view, floor, covers, sight);
      const bare = density.floorCoverage(view, floor, { ...covers, zones: [] }, sight);
      const frame = density.frameLanding(view, floor);
      const corner = density.frameLanding(view, floor, [0, 2 / 3, 1 / 3, 1]);
      return { floor, seen: c.seen, covered: c.covered, share: c.share, furnitureOnly: bare.share, plate: frame.plate, past: frame.past, opening: frame.opening, cornerPast: corner.past };
    });
    return { min: density.DENSITY_MIN as number, aspect: cam.aspect, fov: cam.fov, position, rows };
  }, { floors, sight });
}

/** Seated figures the scene holds whose group name starts with `prefix`, per floor (their ancestors carry the floor). */
function seatedPerFloor(page: Page, prefix: string): Promise<number[]> {
  return page.evaluate((pre) => {
    const out = [0, 0, 0];
    window.__livingEnterpriseScene!.traverse((o) => {
      if (!o.name.startsWith(pre)) return;
      for (let p = o.parent; p; p = p.parent) {
        if (typeof p.userData.floor === "number") { out[p.userData.floor] += 1; return; }
      }
    });
    return out;
  }, prefix);
}

const pct = (v: number) => `${(v * 100).toFixed(1)} %`;
const SHOTS = process.env.LE_DENSITY_SHOTS ?? "test-results/density";

test("every floor reads full: the tower in section and each floor preset, with people in the meeting rooms and the lobby", async ({ page }) => {
  test.setTimeout(420_000);
  mkdirSync(SHOTS, { recursive: true });
  await enter(page, "/office", { display: "watch" });
  await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.setAutoPilot(false); s.reset(); });
  for (const size of [{ width: 1440, height: 900 }, { width: 1280, height: 720 }]) {
    await page.setViewportSize(size);
    const label = `${size.width}x${size.height}`;
    await preset(page, "tower-section");
    const r = await measure(page, [0, 1, 2], "section");
    for (const row of r.rows) {
      console.log(`${label} tower-section floor ${row.floor}: ${pct(row.share)} covered (${row.covered} of ${row.seen} samples), ${pct(row.furnitureOnly)} without any zone rug`);
    }
    expect(r.aspect, `${label}: the camera's aspect is the stage's`).toBeGreaterThan(1);
    for (const row of r.rows) {
      expect(row.seen, `${label} floor ${row.floor}: the frame shows this floor`).toBeGreaterThan(200);
      expect(row.share, `${label} floor ${row.floor}: ${row.covered} of ${row.seen} samples covered`).toBeGreaterThanOrEqual(r.min);
    }
    // The idle office (t = 0): rooms are in session on every floor, and visitors wait in the lobby, once the figures have loaded.
    await expect.poll(async () => (await seatedPerFloor(page, "meeting-guest-")).every((n) => n >= 3), { timeout: 60_000, message: `${label}: three or more colleagues in a meeting room on every floor` }).toBe(true);
    await expect.poll(async () => (await seatedPerFloor(page, "lobby-waiting-"))[0], { timeout: 60_000, message: `${label}: visitors waiting on the lobby's sofas` }).toBeGreaterThanOrEqual(3);
    console.log(`${label} meeting colleagues per floor: ${(await seatedPerFloor(page, "meeting-guest-")).join(" / ")}; waiting in the lobby: ${(await seatedPerFloor(page, "lobby-waiting-"))[0]}`);
    await page.screenshot({ path: `${SHOTS}/tower-section-${label}.png` });

    for (const floor of [0, 1, 2]) {
      await preset(page, `floor-${floor}`);
      const [row] = (await measure(page, [floor], "floor")).rows;
      console.log(`${label} floor-${floor}: ${pct(row.share)} of the floor in frame occupied (${row.covered} of ${row.seen}), floor ${pct(row.plate)} of the frame, the void ${pct(row.opening)}, past the plate ${pct(row.past)} of the frame and ${pct(row.cornerPast)} of the bottom-left corner`);
      expect(row.share, `${label} floor-${floor}: occupied share`).toBeGreaterThanOrEqual(r.min);
      expect(row.plate, `${label} floor-${floor}: the floor fills the frame`).toBeGreaterThanOrEqual(0.6);
      expect(row.cornerPast, `${label} floor-${floor}: facade in the bottom-left corner`).toBe(0);
      expect(row.past, `${label} floor-${floor}: facade in the frame`).toBeLessThanOrEqual(0.08);
      expect(row.opening, `${label} floor-${floor}: the atrium's void in the frame`).toBeLessThanOrEqual(0.05);
      if (floor === 0) await expect.poll(async () => (await seatedPerFloor(page, "lobby-waiting-"))[0], { timeout: 60_000 }).toBeGreaterThanOrEqual(3);
      await page.screenshot({ path: `${SHOTS}/floor-${floor}-${label}.png` });
    }
  }
});
