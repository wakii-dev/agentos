/**
 * Office life in a real browser (owner 2026-11-08: "free staff get up and move so the office feels alive";
 * src/scene/officeLife/**, src/demo/officeLife.ts). The unit tests (src/scene/officeLife/officeLife.test.ts) hold every
 * guarantee of the plan; this lane checks the scene draws it:
 *
 *   1. The idle office (t = 0) has people at the café and at the collaboration tables, 3 to 5 away per floor in view, and
 *      each of them is drawn where its pose says, on its own floor's walking surface.
 *   2. A walker, played at the default speed in Smooth ("Mượt", the lightest drive), moves every frame without a jump and
 *      its skeleton is posed every frame (never held between updates).
 *   3. Live Mode has none of it.
 *
 * Captures of the café (floor 1) and the tower in section at t = 0 go to LE_OFFICE_LIFE_SHOTS (default test-results/office-life).
 */
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { enter, switchToLiveMode } from "./helpers/shell";

declare global {
  interface Window {
    __le_officeLife?: import("../src/scene/officeLife/officeLifeDebug").OfficeLifeDebug;
  }
}

const SHOTS = process.env.LE_OFFICE_LIFE_SHOTS ?? "test-results/office-life";
const debug = (page: Page) => page.evaluate(() => JSON.parse(JSON.stringify(window.__le_officeLife ?? null)) as import("../src/scene/officeLife/officeLifeDebug").OfficeLifeDebug | null);

async function frames(page: Page, n = 3): Promise<void> {
  await page.evaluate((k) => new Promise<void>((done) => { let i = 0; const step = () => (++i >= k ? done() : requestAnimationFrame(step)); requestAnimationFrame(step); }), n);
}

async function preset(page: Page, p: string): Promise<void> {
  await expect.poll(() => page.evaluate((name) => {
    const s = window.__livingEnterpriseStore!.getState();
    if (s.camera.preset !== name) s.setCameraPreset(name as never);
    return window.__livingEnterpriseStore!.getState().camera.preset;
  }, p), { timeout: 30_000 }).toBe(p);
  let last = "";
  await expect.poll(async () => {
    const now = await page.evaluate(() => window.__livingEnterpriseCamera!.position.toArray().map((v) => v.toFixed(3)).join(","));
    const still = now === last;
    last = now;
    return still;
  }, { timeout: 30_000, intervals: [400] }).toBe(true);
}

/** Where each away person's figure is drawn (world x, y, z of its `worker-<id>` group), and the walking surface of its floor. */
function drawn(page: Page, ids: string[]) {
  return page.evaluate(async (list) => {
    const load = (path: string) => import(/* @vite-ignore */ path);
    const levels = await load("/src/engine/levels.ts");
    const out: Record<string, { x: number; y: number; z: number; floorY: number; floor: number } | null> = {};
    for (const id of list) {
      const g = window.__livingEnterpriseScene!.getObjectByName(`worker-${id}`);
      if (!g) { out[id] = null; continue; }
      const v = g.getWorldPosition(g.position.clone());
      const floor = g.userData.floor as number;
      out[id] = { x: v.x, y: v.y, z: v.z, floorY: levels.floorY(floor), floor };
    }
    return out;
  }, ids);
}

test("free staff are up and about in the office: at the café and the collaboration tables, walking, on their own floor, and none in Live Mode", async ({ page }) => {
  test.setTimeout(420_000);
  mkdirSync(SHOTS, { recursive: true });
  await page.setViewportSize({ width: 1440, height: 900 });
  await enter(page, "/office", { display: "watch" });
  await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.setAutoPilot(false); s.reset(); });

  // ── 1. The idle office ──
  for (const [view, floors] of [["floor-1", [1]], ["floor-0", [0]], ["tower-section", [0, 1, 2]]] as const) {
    await preset(page, view);
    await expect.poll(async () => { const d = await debug(page); return d?.state === "demo" && floors.every((f) => d.planned.includes(f)); }, { timeout: 60_000, message: `${view}: office life planned` }).toBe(true);
    await frames(page, 4);
    const d = (await debug(page))!;
    expect(d.tMs).toBe(0);
    for (const f of floors) {
      const here = d.away.filter((a) => a.floor === f);
      expect(here.length, `${view} floor ${f}: away at t = 0`).toBeGreaterThanOrEqual(3);
      expect(here.length, `${view} floor ${f}: away at t = 0`).toBeLessThanOrEqual(5);
      expect(d.maxAway[f], `floor ${f}: most away at once over the mission`).toBeLessThanOrEqual(5);
      // The idle office stands still: everyone away is settled at a spot, nobody is walking.
      expect(here.filter((a) => a.moving), `${view} floor ${f}: walking at t = 0`).toEqual([]);
    }
    if (view === "floor-1") expect(d.away.some((a) => a.zoneId === "f1-cafe"), "floor 1: someone at the café").toBe(true);
    if (view === "floor-0") expect(d.away.some((a) => a.zoneId === "f0-collab"), "floor 0: someone at the collaboration tables").toBe(true);
    // Drawn where the pose says, standing on its own floor. In the tower in section the upper floors are drawn behind the
    // section line only (building/floorView.ts keepsZ), so a person in front of it is not drawn there.
    const ids = d.away.filter((a) => floors.includes(a.floor as never)).map((a) => a.id);
    const at = await drawn(page, ids);
    for (const a of d.away.filter((x) => floors.includes(x.floor as never))) {
      const g = at[a.id];
      if (view === "tower-section" && a.floor > 0 && a.z > 5) { expect(g, `${view}: ${a.id} in front of the section line`).toBeNull(); continue; }
      expect(g, `${view}: ${a.id} is drawn`).not.toBeNull();
      expect(Math.hypot(g!.x - a.x, g!.z - a.z), `${view}: ${a.id} drawn at its pose`).toBeLessThan(0.05);
      expect(g!.floor, `${view}: ${a.id} on its floor`).toBe(a.floor);
      expect(Math.abs(g!.y - g!.floorY), `${view}: ${a.id} on its floor's surface`).toBeLessThan(0.01);
    }
    console.log(`${view}: away at t = 0 ${floors.map((f) => `floor ${f} ${d.away.filter((a) => a.floor === f).length} (${d.away.filter((a) => a.floor === f).map((a) => `${a.purpose}${a.zoneId ? `@${a.zoneId}` : ""}`).join(", ")})`).join("; ")}; most away at once ${JSON.stringify(d.maxAway)}`);
    await page.screenshot({ path: `${SHOTS}/${view}-t0.png` });
    // Close up, the stage only (no panel over it): whoever holds the café and the collaboration tables of the floor in view.
    if (floors.length === 1) {
      for (const a of d.away.filter((x) => x.floor === floors[0] && x.zoneId).slice(0, 2)) {
        await page.evaluate((id) => window.__livingEnterpriseStore!.getState().followWorker(id), a.id);
        await page.waitForTimeout(2500);
        await page.getByTestId("office-canvas").screenshot({ path: `${SHOTS}/${view}-${a.purpose}-${a.zoneId}.png` });
      }
      await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.selectWorker(null); s.setCameraPreset("executive-overview"); });
    }
  }

  // ── 2. A walker on floor 1, in Smooth, played at the default speed ──
  await page.evaluate(() => window.__livingEnterpriseStore!.getState().setQuality("smooth"));
  await expect(page.getByTestId("office-canvas")).toHaveAttribute("data-render-tier", "smooth", { timeout: 30_000 });
  await preset(page, "floor-1");
  const walk = await page.evaluate(async () => {
    const load = (path: string) => import(/* @vite-ignore */ path);
    const [enc, life] = await Promise.all([load("/src/scene/encounters.ts"), load("/src/scene/officeLife/index.ts")]);
    const s = window.__livingEnterpriseStore!.getState();
    const plan = life.officeLifeOf(s, enc.scheduleOf(s)!)!;
    // The first walk on floor 1 of at least 6 m that starts after the first few seconds.
    const o = plan.floor(1).outings.find((x: { tStand: number; tArrive: number; out: { length: number } }) => Number.isFinite(x.tStand) && x.tStand > 8_000 && x.out.length >= 6)!;
    return { id: o.worker as string, from: o.tStand as number, to: o.tArrive as number };
  });
  await page.evaluate((t) => { const s = window.__livingEnterpriseStore!.getState(); s.seek(t); window.__livingEnterpriseStore!.getState().pause(); }, walk.from + 600);
  await frames(page, 4);
  await page.screenshot({ path: `${SHOTS}/floor-1-walking.png` });
  // Close up on the walker, a few metres into the walk, then back to where the walk starts for the frame-by-frame check.
  await page.evaluate(({ id, t }) => { const s = window.__livingEnterpriseStore!.getState(); s.followWorker(id); s.seek(t); window.__livingEnterpriseStore!.getState().pause(); }, { id: walk.id, t: (walk.from + walk.to) / 2 });
  await page.waitForTimeout(3000);
  await page.getByTestId("office-canvas").screenshot({ path: `${SHOTS}/floor-1-walking-close.png` });
  await page.evaluate((t) => { const s = window.__livingEnterpriseStore!.getState(); s.seek(t); window.__livingEnterpriseStore!.getState().pause(); }, walk.from + 600);
  await frames(page, 4);
  const samples = await page.evaluate(async ({ id, frames }) => {
    const g = window.__livingEnterpriseScene!.getObjectByName(`worker-${id}`)!;
    let bone: import("three").Bone | null = null;
    g.traverse((o) => { if (!bone && (o as import("three").Bone).isBone && o.name === "DEF-thighL") bone = o as import("three").Bone; });
    const st = window.__livingEnterpriseStore!.getState();
    st.resume();
    const out: { x: number; z: number; t: number; q: number[] }[] = [];
    await new Promise<void>((done) => {
      const step = () => {
        const v = g.getWorldPosition(g.position.clone());
        out.push({ x: v.x, z: v.z, t: window.__livingEnterpriseStore!.getState().tMs, q: bone ? (bone as import("three").Bone).quaternion.toArray() : [] });
        if (out.length >= frames) done(); else requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
    window.__livingEnterpriseStore!.getState().pause();
    return out;
  }, { id: walk.id, frames: 40 });
  const during = samples.filter((p) => p.t > walk.from && p.t < walk.to);
  expect(during.length, "frames sampled during the walk").toBeGreaterThanOrEqual(20);
  let moved = 0;
  let posed = 0;
  let maxStep = 0;
  for (let i = 1; i < during.length; i++) {
    const step = Math.hypot(during[i].x - during[i - 1].x, during[i].z - during[i - 1].z);
    maxStep = Math.max(maxStep, step);
    if (step > 1e-4) moved++;
    if (during[i].q.some((v, k) => Math.abs(v - during[i - 1].q[k]) > 1e-6)) posed++;
  }
  console.log(`walker ${walk.id}: ${during.length} frames, moved in ${moved}, posed in ${posed}, largest step ${maxStep.toFixed(3)} m`);
  // Every frame whose clock advanced moves the walker and poses its legs; no frame jumps (2.2 m/s covers a long frame at 1.6 m/s).
  const advanced = during.slice(1).filter((p, i) => p.t > during[i].t).length;
  expect(moved).toBeGreaterThanOrEqual(advanced - 1);
  expect(posed).toBeGreaterThanOrEqual(advanced - 1);
  expect(maxStep).toBeLessThan(0.25);

  // ── 3. Live Mode ──
  await switchToLiveMode(page);
  await frames(page, 4);
  const live = (await debug(page))!;
  expect(live.state).toBe("live");
  expect(live.away).toEqual([]);
});
