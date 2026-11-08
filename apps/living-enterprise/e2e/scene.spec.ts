/**
 * Scene lane (Stage 4, packets Stage 5): visible coordination in a real browser on SwiftShader. Work packets,
 * the follow-workflow camera, the team pods at the default and top-down views, the rewind path's
 * brightness, and the in-person vs call share measured from a real run of the store.
 * Reads the DEV hooks `window.__livingEnterpriseStore` and `window.__le_scene` (src/scene/sceneDebug.ts).
 * Captures go to test-results/scene/ (gitignored) and are listed in the Stage 4 scene handoff.
 */
import { expect, test, type Page } from "@playwright/test";
import { copyFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import type * as THREE from "three";
import type { SceneDebug } from "../src/scene/sceneDebug";

const OUT = "test-results/scene";
/** Playwright empties test-results at the start of EVERY run, other runs' included: keep a copy outside it (repo tmp/, gitignored). Round 3 captures. */
const KEEP = resolve(process.cwd(), "../../tmp/le-hero-r3b/scene-lane");

async function capture(page: Page, name: string): Promise<void> {
  mkdirSync(OUT, { recursive: true });
  mkdirSync(KEEP, { recursive: true });
  const file = `${OUT}/${name}.png`;
  await page.screenshot({ path: file });
  copyFileSync(file, `${KEEP}/${name}.png`);
}

function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  return errors;
}

/** Past the intro, through the store (SwiftShader can block the main thread for the whole intro). The attract loop is off unless asked for. */
async function enter(page: Page, opts: { attract?: boolean } = {}): Promise<void> {
  await page.goto("/office");
  await page.waitForFunction(() => !!window.__livingEnterpriseStore && !!document.querySelector('[data-testid="stage"]'), null, { timeout: 60_000 });
  await expect.poll(() => page.evaluate((attract) => {
    const s = window.__livingEnterpriseStore!.getState();
    if (s.intro !== "done") s.setIntro("done");
    if (!attract) s.setAutoPilot(false);
    return window.__livingEnterpriseStore!.getState().intro;
  }, !!opts.attract), { timeout: 30_000 }).toBe("done");
  await expect(page.getByTestId("intro-title-card")).toBeHidden({ timeout: 60_000 });
  await page.waitForFunction(() => !!window.__le_scene?.ready, null, { timeout: 60_000 });
}

const scene = (page: Page) => page.evaluate(() => JSON.parse(JSON.stringify(window.__le_scene)) as SceneDebug);

/** Where a person sits, from the store. */
async function seatOf(page: Page, id: string): Promise<[number, number, number]> {
  return page.evaluate((who) => {
    const s = window.__livingEnterpriseStore!.getState();
    const p = [...s.workers, ...s.humans].find((x) => x.id === who);
    if (!p) throw new Error(`no person ${who}`);
    return p.workstation.position;
  }, id);
}

const dist2 = (a: readonly number[], b: readonly number[]) => Math.hypot(a[0] - b[0], a[2] - b[2]);

/** Mean luminance (0..255) of the centre of the stage, measured on a real capture decoded in the page. */
async function centreBrightness(page: Page): Promise<number> {
  const vp = page.viewportSize()!;
  const size = 320;
  const png = await page.screenshot({ clip: { x: vp.width / 2 - size / 2, y: vp.height / 2 - size / 2, width: size, height: size } });
  return page.evaluate(async (b64) => {
    const img = new Image();
    img.src = `data:image/png;base64,${b64}`;
    await img.decode();
    const c = document.createElement("canvas");
    c.width = img.width;
    c.height = img.height;
    const ctx = c.getContext("2d")!;
    ctx.drawImage(img, 0, 0);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    let sum = 0;
    for (let i = 0; i < d.length; i += 4) sum += 0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2];
    return sum / (d.length / 4);
  }, png.toString("base64"));
}

interface HeroTimes { id: string; durationMs: number; handoff: { t: number; from: string; to: string }; approval: { t: number; stepId: string; approver?: string } }

/** The hero mission's moments, read from the script at runtime: a digital worker's handoff and the approval gate. */
async function heroTimes(page: Page): Promise<HeroTimes> {
  return page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    const m = s.missions[0];
    const people = new Set(s.humans.map((h) => h.id));
    const handoff = m.events.find((e) => e.type === "handoff" && !people.has(e.from));
    const approval = m.events.find((e) => e.type === "approval.requested");
    if (!handoff || handoff.type !== "handoff" || !approval || approval.type !== "approval.requested") throw new Error("the hero mission has no handoff or no approval");
    return { id: m.id, durationMs: m.durationMs, handoff: { t: handoff.t, from: handoff.from, to: handoff.to }, approval: { t: approval.t, stepId: approval.stepId, approver: approval.approverId } };
  });
}

async function seekTo(page: Page, tMs: number): Promise<void> {
  await page.evaluate((t) => window.__livingEnterpriseStore!.getState().seek(t), tMs);
}

/** Where the rendered camera is now, and the frame count. Not `__le_scene.position`: that is CameraControls' goal (getPosition's end value), already at the preset while the camera is still flying there. */
const liveCamera = (page: Page) => page.evaluate(() => ({ frame: window.__le_scene!.frame, position: window.__livingEnterpriseCamera!.position.toArray() }));

/** Wait until the camera has stopped moving: two reads at least three rendered frames apart within 2 cm (SwiftShader can take over a second per frame, so wall-clock alone proves nothing). */
async function settled(page: Page): Promise<void> {
  await expect.poll(async () => {
    const a = await liveCamera(page);
    await expect.poll(() => scene(page).then((d) => d.frame), { timeout: 20_000, intervals: [100] }).toBeGreaterThanOrEqual(a.frame + 3);
    const b = await liveCamera(page);
    return Math.hypot(a.position[0] - b.position[0], a.position[1] - b.position[1], a.position[2] - b.position[2]);
  }, { timeout: 40_000, intervals: [200] }).toBeLessThan(0.02);
}

/** The follow marker on the floor: shown, and where. */
async function followMarker(page: Page): Promise<{ visible: boolean; x: number; z: number }> {
  return page.evaluate(() => {
    const g = window.__livingEnterpriseScene!.getObjectByName("follow-marker");
    if (!g) throw new Error("no follow marker in the scene");
    return { visible: g.visible, x: g.position.x, z: g.position.z };
  });
}

/** Normalised device coordinates of a world point for the live camera; |x|,|y| ≤ 1 means on screen. */
async function ndc(page: Page, points: [number, number, number][]): Promise<[number, number, number][]> {
  return page.evaluate((pts) => {
    const camera = window.__livingEnterpriseCamera!;
    camera.updateMatrixWorld();
    const v = camera.position.clone();
    return pts.map(([x, y, z]) => { v.set(x, y, z).project(camera); return [v.x, v.y, v.z] as [number, number, number]; });
  }, points);
}

/** App constants the assertions are tied to, read at runtime from the dev server's own modules (never copied here). */
interface AppConstants { overview: [number, number, number]; podReachM: number; minFigurePx: number; maxFigurePx: number; sectionMinFigurePx: number; heroPods: string[]; defaultFloor: number }
async function appConstants(page: Page): Promise<AppConstants> {
  return page.evaluate(async () => {
    const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
    const presets = await load("/src/engine/presets.ts");
    const pods = await load("/src/demo/pods.ts");
    const pose = (presets.PRESET_POSE as Record<string, { position: [number, number, number] }>)["executive-overview"];
    return {
      overview: pose.position, podReachM: pods.POD_REACH_M as number, minFigurePx: presets.DEFAULT_FRAME_MIN_FIGURE_PX as number, maxFigurePx: presets.DEFAULT_FRAME_MAX_FIGURE_PX as number,
      sectionMinFigurePx: presets.SECTION_MIN_FIGURE_PX as number, heroPods: [...(presets.HERO_PODS as string[])],
      defaultFloor: (presets.PRESET_FLOOR as Record<string, number>)["executive-overview"],
    };
  });
}

/**
 * Every pod's rug centre in WORLD space, with its floor (Stage 6B: each pod's marker group stands on its
 * floor, so a rug's local position is relative to that floor; src/scene/PodMarkers.tsx).
 */
async function rugsOf(page: Page): Promise<{ id: string; floor: number; at: [number, number, number]; corners: [number, number, number][] }[]> {
  return page.evaluate(() => (window.__livingEnterpriseScene!.getObjectByName("pods")?.children ?? []).map((g) => {
    const rug = g.children[0];
    const v = rug.getWorldPosition(rug.position.clone());
    const { w = 0, d = 0 } = rug.userData as { w?: number; d?: number };
    const corners = [[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([sx, sz]) => [v.x + sx * w / 2, v.y, v.z + sz * d / 2] as [number, number, number]);
    return { id: g.name.replace(/^pod-/, ""), floor: Number(g.userData.floor), at: [v.x, v.y, v.z] as [number, number, number], corners };
  }));
}

/** Pods with no part of their rug (centre or a corner) on screen: they cannot be told apart from the default view. */
async function rugsOffScreen(page: Page, rugs: { id: string; at: [number, number, number]; corners: [number, number, number][] }[]): Promise<string[]> {
  const off: string[] = [];
  for (const r of rugs) {
    const seen = await ndc(page, [r.at, ...r.corners]);
    if (!seen.some(([x, y, z]) => Math.abs(x) < 1 && Math.abs(y) < 1 && z < 1)) off.push(r.id);
  }
  return off;
}
/** One pod per person on the floor (src/scene/defaultFrame.test.ts): the count comes from the store. */
// One pod per person who leads a team: the front desk at reception (R-22) leads nobody and has no pod.
const podCount = (page: Page) => page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); return s.humans.filter((h) => s.workers.some((w) => w.supervisorId === h.id)).length; });

/** The work packets as the scene draws them (src/scene/packets/debug.ts, hung on `window.__le_scene.packets`). */
interface Packets { count: number; mission: number; ambient: number; positions: [number, number, number][]; keys: string[]; route: [number, number][] | null; routeKey: string | null; head: number | null }
const packets = (page: Page) => page.evaluate(() => JSON.parse(JSON.stringify((window.__le_scene as unknown as { packets: unknown }).packets)) as Packets);

/** Distance from a plan point to a polyline, and how far along it (metres) the nearest point is. */
function onRoute(route: [number, number][], x: number, z: number): { off: number; along: number } {
  let best = { off: Infinity, along: 0 };
  let run = 0;
  for (let i = 1; i < route.length; i++) {
    const [ax, az] = route[i - 1];
    const [bx, bz] = route[i];
    const len = Math.hypot(bx - ax, bz - az) || 1e-9;
    const k = Math.max(0, Math.min(1, ((x - ax) * (bx - ax) + (z - az) * (bz - az)) / (len * len)));
    const off = Math.hypot(ax + (bx - ax) * k - x, az + (bz - az) * k - z);
    if (off < best.off) best = { off, along: run + k * len };
    run += len;
  }
  return best;
}

/** Mission (non-ambient) links live in the snapshot right now. */
const missionLinks = (page: Page) => page.evaluate(() => window.__livingEnterpriseStore!.getState().snapshot.links.filter((l) => !l.ambient).length);

test.describe("visible coordination", () => {
  test.setTimeout(300_000);

  test("work packets show who hands work to whom, and the follow-workflow camera stays on the work", async ({ page }) => {
    const errors = collectErrors(page);
    await enter(page);
    const hero = await heroTimes(page);
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.selectMission(id); s.reset(); }, hero.id);
    // Default camera, nothing running: no mission packet because no handoff is live, not because of a toggle.
    const idle = await scene(page);
    expect(idle.streams).toBe(0);
    expect(idle.preset).toBe("executive-overview");
    await capture(page, "default-view");

    // The executive starts the mission and the command slice's contract sets the follow preset.
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.setCameraPreset("follow-workflow"); }, hero.id);
    await expect.poll(() => scene(page).then((d) => d.preset)).toBe("follow-workflow");

    // A handoff moment, the packet still travelling: it is drawn and the camera holds both ends.
    await seekTo(page, hero.handoff.t + 3000);
    await expect.poll(() => scene(page), { timeout: 30_000 }).toMatchObject({ streams: 1, following: true, shot: `handoff|${hero.handoff.from}|${hero.handoff.to}` });
    const from = await seatOf(page, hero.handoff.from);
    const to = await seatOf(page, hero.handoff.to);
    const mid = [(from[0] + to[0]) / 2, 0, (from[2] + to[2]) / 2];
    await expect.poll(async () => dist2((await scene(page)).target, mid), { timeout: 30_000 }).toBeLessThan(dist2(from, to) / 2 + 2);
    // Both nameplates are up at the two ends, so the viewer can read who hands to whom, and neither
    // end is behind a column (the two-shot refuses such a spot; a hidden end would be a tag over nothing).
    await expect(page.getByTestId(`nameplate-${hero.handoff.from}`)).toBeVisible();
    await expect(page.getByTestId(`nameplate-${hero.handoff.to}`)).toBeVisible();
    const atHandoff = await scene(page);
    expect(atHandoff.hidden).not.toContain(hero.handoff.from);
    expect(atHandoff.hidden).not.toContain(hero.handoff.to);
    // The beat has a subject: the receiver carries the follow marker and the bright tag.
    expect(atHandoff.subject).toBe(hero.handoff.to);
    await expect(page.getByTestId(`nameplate-${hero.handoff.to}`)).toHaveAttribute("data-follow", "true");
    const marker = await followMarker(page);
    expect(marker.visible).toBe(true);
    expect(dist2([marker.x, 0, marker.z], to)).toBeLessThan(1.5);
    await settled(page);
    await capture(page, "live-handoff");
    // The work packet: one card on its way, on an aisle route from the sender's monitor to the
    // receiver's, on screen, and moving forward along that route (it has a direction).
    const flight = await packets(page);
    expect(flight.mission).toBeGreaterThanOrEqual(1);
    expect(flight.routeKey).toMatch(new RegExp(`^${hero.handoff.from}>${hero.handoff.to}#`));
    const route = flight.route!;
    expect(route.length, "an aisle route, not a straight line").toBeGreaterThanOrEqual(3);
    expect(dist2([route[0][0], 0, route[0][1]], from)).toBeLessThan(1.5);
    expect(dist2([route[route.length - 1][0], 0, route[route.length - 1][1]], to)).toBeLessThan(1.5);
    const card = flight.positions[flight.keys.indexOf(flight.routeKey!)];
    expect(card, "the packet the camera rides with is drawn").toBeDefined();
    const first = onRoute(route, card[0], card[2]);
    expect(first.off, "the card is on its route").toBeLessThan(0.3);
    const [onScreen] = await ndc(page, [card]);
    expect(Math.abs(onScreen[0]), "the packet is in frame").toBeLessThan(1);
    expect(Math.abs(onScreen[1]), "the packet is in frame").toBeLessThan(1);
    await seekTo(page, hero.handoff.t + 5000);
    await framesLater(page, 2);
    const later = await packets(page);
    const card2 = later.positions[later.keys.indexOf(flight.routeKey!)];
    expect(onRoute(route, card2[0], card2[2]).along, "the packet moves from sender to receiver").toBeGreaterThan(first.along + 0.5);
    console.log(`packet at ${first.along.toFixed(1)} m then ${onRoute(route, card2[0], card2[2]).along.toFixed(1)} m of a ${route.length}-point route`);
    // The toggle turns packets off, and back on.
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().toggle("showLinks"));
    await expect.poll(() => scene(page).then((d) => d.streams), { timeout: 30_000 }).toBe(0);
    await expect.poll(() => packets(page).then((d) => d.count), { timeout: 30_000 }).toBe(0);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().toggle("showLinks"));

    // The packet docks: the receiver's plate flashes and the camera settles on them, within a few metres.
    await seekTo(page, hero.handoff.t + 9000);
    await expect.poll(() => scene(page), { timeout: 30_000 }).toMatchObject({ streams: 1, shot: `worker|${hero.handoff.to}`, subject: hero.handoff.to });
    await expect(page.getByTestId(`nameplate-${hero.handoff.to}`)).toHaveAttribute("data-landing", "true");
    await expect(page.getByTestId(`nameplate-${hero.handoff.to}`)).toHaveAttribute("data-follow", "true");
    await expect.poll(async () => dist2((await scene(page)).target, to), { timeout: 30_000 }).toBeLessThan(4.5);
    await settled(page);
    await capture(page, "landed-on-receiver");

    // Once the handoff is over nothing is drawn: never a static web of lines.
    await seekTo(page, hero.handoff.t + 25_000);
    await expect.poll(() => scene(page).then((d) => d.streams), { timeout: 30_000 }).toBe(0);

    // The approval gate: the approver is the subject.
    await seekTo(page, hero.approval.t + 2000);
    await expect.poll(() => scene(page).then((d) => d.shot), { timeout: 30_000 }).toMatch(/^approval\|/);
    if (hero.approval.approver) {
      const approver = await seatOf(page, hero.approval.approver);
      await expect.poll(async () => dist2((await scene(page)).target, approver), { timeout: 30_000 }).toBeLessThan(6);
    }
    await settled(page);
    await capture(page, "approval-gate");

    // Mission completed: the camera rises to a wide shot of the whole floor for the Value Reveal.
    await seekTo(page, hero.durationMs);
    await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().playback)).toBe("finished");
    await expect.poll(() => scene(page).then((d) => d.shot), { timeout: 30_000 }).toBe("done");
    await expect.poll(() => scene(page).then((d) => d.position[1]), { timeout: 45_000 }).toBeGreaterThan(14);
    await settled(page);
    await capture(page, "mission-completed-wide");

    // Any other preset ends follow mode.
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("isometric"));
    await expect.poll(() => scene(page), { timeout: 30_000 }).toMatchObject({ preset: "isometric", following: false });
    await settled(page);
    await capture(page, "top-down-pods");
    expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
  });

  test("a packet is never sent by a person, and the toggle turns packets off", async ({ page }) => {
    await enter(page);
    const human = await page.evaluate(() => {
      const s = window.__livingEnterpriseStore!.getState();
      const m = s.missions[0];
      const people = new Set(s.humans.map((h) => h.id));
      const e = m.events.find((x) => x.type === "handoff" && people.has(x.from));
      if (!e || e.type !== "handoff") throw new Error("no handoff from a person in the hero mission");
      s.selectMission(m.id);
      s.startMission(m.id);
      s.pause();
      return e.t;
    });
    await seekTo(page, human + 3000);
    // Ambient traffic may be live too: count the mission's own links from the store.
    await expect.poll(() => missionLinks(page), { timeout: 30_000 }).toBe(1);
    await expect.poll(() => scene(page).then((d) => d.streams), { timeout: 30_000 }).toBe(0);
    const digital = await heroTimes(page);
    await seekTo(page, digital.handoff.t + 3000);
    await expect.poll(() => scene(page).then((d) => d.streams), { timeout: 30_000 }).toBe(1);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().toggle("showLinks"));
    await expect.poll(() => scene(page).then((d) => d.streams), { timeout: 30_000 }).toBe(0);
  });
});

/**
 * Leads of the pods on the floor the default camera stands on (Stage 6B premise, coordinator-approved: the
 * default view is the owner's one-floor, eye-level hero view; the pods of the other floors are under its
 * slab and their banners hidden; all of them show in the tower-in-section preset). Read from the app.
 */
async function podsOnDefaultFloor(page: Page): Promise<string[]> {
  return page.evaluate(async () => {
    const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
    const presets = await load("/src/engine/presets.ts");
    const levels = await load("/src/engine/levels.ts");
    const floor = (presets.PRESET_FLOOR as Record<string, number>)["executive-overview"];
    const floorOf = levels.floorOf as (y: number) => number;
    const s = window.__livingEnterpriseStore!.getState();
    return s.humans.filter((h) => s.workers.some((w) => w.supervisorId === h.id) && floorOf(h.workstation.position[1] ?? 0) === floor).map((h) => h.id);
  });
}

test.describe("team pods", () => {
  test.setTimeout(240_000);

  test("one pod per person, each digital worker beside its lead, every banner of the default floor readable from the default camera", async ({ page }) => {
    await enter(page);
    // Banners are a display layer, off in the calm default preset "watch" (Stage 6B HUD): the executive's preset shows them.
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setDisplayPreset("lead"));
    const { podReachM } = await appConstants(page);
    const pods = await page.evaluate((reach) => {
      const s = window.__livingEnterpriseStore!.getState();
      const leads = new Map(s.humans.map((h) => [h.id, h]));
      const far: string[] = [];
      for (const w of s.workers) {
        const lead = w.supervisorId ? leads.get(w.supervisorId) : undefined;
        if (!lead) { far.push(`${w.id}: no lead`); continue; }
        const d = Math.hypot(w.workstation.position[0] - lead.workstation.position[0], w.workstation.position[2] - lead.workstation.position[2]);
        if (d > reach) far.push(`${w.id} is ${d.toFixed(1)} m from ${lead.id}`);
      }
      const ams = s.workers.find((w) => w.id === "w_coordinator");
      const rugs = window.__livingEnterpriseScene?.getObjectByName("pods")?.children.length ?? -1;
      // Leads: people with a team (the front desk at reception leads nobody).
      return { far, leads: [...leads.keys()].filter((id) => s.workers.some((w) => w.supervisorId === id)).length, amsLead: ams?.supervisorId, rugs };
    }, podReachM);
    const n = await podCount(page);
    expect(n).toBeGreaterThan(0);
    expect(pods.far).toEqual([]);
    expect(pods.leads).toBe(n);
    expect(pods.amsLead).toBe("h_ams_lead");
    expect(pods.rugs).toBe(n);
    const banners = page.locator("[data-testid^=pod-banner-]");
    await expect(banners).toHaveCount(n);
    const vp = page.viewportSize()!;
    const onShow = await podsOnDefaultFloor(page);
    expect(onShow.length).toBeGreaterThan(0);
    const boxes: { x: number; y: number; width: number; height: number }[] = [];
    for (const id of onShow) {
      const b = page.getByTestId(`pod-banner-${id}`);
      await expect(b).toBeVisible({ timeout: 30_000 });
      const box = await b.boundingBox();
      expect(box, `banner ${id} has a box`).not.toBeNull();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(vp.width);
      expect(box!.height, "banner text height readable").toBeGreaterThanOrEqual(30);
      boxes.push(box!);
    }
    // Banners never stack on one another: a banner under another is two unreadable banners.
    for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i];
      const b = boxes[j];
      const overlap = a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
      expect(overlap, `banners ${i} and ${j} overlap`).toBe(false);
    }
    await capture(page, "pods-default");
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("isometric"));
    await expect.poll(() => scene(page).then((d) => d.position[1]), { timeout: 45_000 }).toBeGreaterThan(15);
    await capture(page, "pods-isometric");
  });

  for (const vp of [{ width: 1440, height: 900 }, { width: 1280, height: 720 }]) {
    test(`at ${vp.width}×${vp.height} no pod banner sits on the header band, the KPI strip or any floating UI`, async ({ page }) => {
      await page.setViewportSize(vp);
      await enter(page);
      // The executive's view shows the banners with the KPI strip and the team strip (display preset "lead").
      await page.evaluate(() => window.__livingEnterpriseStore!.getState().setDisplayPreset("lead"));
      const chromeIds = ["top-band", "header", "kpi-bar", "pod-strip", "panel-toggle", "timeline-bar", "nav-rail"];
      const hitsNow = () => page.evaluate((ids) => {
        const rects = ids.flatMap((id) => {
          const el = document.querySelector(`[data-testid="${id}"]`);
          const r = el?.getBoundingClientRect();
          return r && r.width > 0 && r.height > 0 ? [{ id, r }] : [];
        });
        const hits: string[] = [];
        let shown = 0;
        for (const el of document.querySelectorAll<HTMLElement>('[data-testid^="pod-banner-"]')) {
          if (getComputedStyle(el).visibility !== "visible") continue;
          shown++;
          const b = el.getBoundingClientRect();
          for (const { id, r } of rects) if (b.left < r.right && b.right > r.left && b.top < r.bottom && b.bottom > r.top) hits.push(`${el.dataset.testid} on ${id}`);
        }
        return { shown, hits };
      }, chromeIds);
      await expect.poll(async () => (await hitsNow()).shown, { timeout: 30_000 }).toBeGreaterThan(0);
      for (let i = 0; i < 3; i++) {
        await page.waitForTimeout(1_500);
        const { hits } = await hitsNow();
        expect(hits).toEqual([]);
      }
    });
  }
});

test.describe("rewind path", () => {
  test.setTimeout(300_000);

  test("no black frame while scrubbing backwards, jumping to start, switching missions, with reduced motion, on the degraded tier", async ({ page }) => {
    await enter(page);
    const tier = await page.getByTestId("office-canvas").getAttribute("data-render-tier");
    const readings: { what: string; brightness: number }[] = [];
    const read = async (what: string) => { readings.push({ what, brightness: await centreBrightness(page) }); };
    const ids = await page.evaluate(() => window.__livingEnterpriseStore!.getState().missions.map((m) => ({ id: m.id, durationMs: m.durationMs })));
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.setSpeed(16); }, ids[0].id);
    await page.waitForTimeout(1500);
    await read("running");
    // Scrub backwards during a running mission, in steps.
    for (const t of [400_000, 300_000, 200_000, 100_000, 50_000]) { await seekTo(page, t); await read(`scrub back to ${t / 1000}s`); }
    await seekTo(page, 0);
    await read("jump to start");
    // Switch missions mid-run.
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.setSpeed(16); }, ids[1].id);
    await page.waitForTimeout(800);
    await read("switched mission");
    await seekTo(page, ids[1].durationMs);
    await read("finished");
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().reset());
    await read("reset to idle");
    // Reduced motion: camera cuts instead of tweens.
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.setReducedMotion(true); s.startMission(id); s.setCameraPreset("follow-workflow"); }, ids[2].id);
    await page.waitForTimeout(800);
    await read("reduced motion, follow");
    for (const t of [250_000, 120_000, 0]) { await seekTo(page, t); await read(`reduced motion scrub to ${t / 1000}s`); }
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setReducedMotion(false));
    console.log(`render tier: ${tier}; readings: ${JSON.stringify(readings)}`);
    const dark = readings.filter((r) => r.brightness < 6);
    expect(dark, "a black frame on the rewind path").toEqual([]);
  });
});

test.describe("how work changes hands", () => {
  test.setTimeout(300_000);

  test("in-person vs call share per mission, measured over a full cycle of the store", async ({ page }) => {
    await enter(page);
    const shares = await page.evaluate(() => {
      const store = window.__livingEnterpriseStore!;
      const out: Record<string, Record<string, number>> = {};
      for (const m of store.getState().missions) {
        store.getState().selectMission(m.id);
        store.getState().startMission(m.id);
        store.getState().pause();
        // One full cycle, second by second: the telemetry tallies every encounter the office shows.
        for (let t = 0; t <= m.durationMs; t += 1000) store.getState().seek(t);
        const tally: Record<string, number> = {};
        for (const kind of Object.values(window.__le_scene!.seen)) tally[kind] = (tally[kind] ?? 0) + 1;
        out[m.id] = tally;
      }
      return out;
    });
    let inPerson = 0;
    let remote = 0;
    // KINDS (2026-11-08, premise change, coordinator decision 2): an automation worker is a station and never
    // leaves its desk, so its handoffs are packets. A packet is a direct handoff, not a call: counted with in person.
    for (const [id, tally] of Object.entries(shares)) {
      const walk = (tally.walk ?? 0) + (tally.meet ?? 0) + (tally.packet ?? 0);
      const call = (tally.call ?? 0) + (tally.brief ?? 0);
      inPerson += walk;
      remote += call;
      console.log(`${id}: in person or packet ${walk} (walk ${tally.walk ?? 0}, meet ${tally.meet ?? 0}, packet ${tally.packet ?? 0}) · remote ${call} (call ${tally.call ?? 0}, brief ${tally.brief ?? 0})`);
      expect(walk + call, `${id} shows encounters`).toBeGreaterThan(0);
    }
    console.log(`all missions: in person ${inPerson} / ${inPerson + remote} = ${((100 * inPerson) / (inPerson + remote)).toFixed(0)}%`);
    expect(inPerson / (inPerson + remote)).toBeGreaterThanOrEqual(0.4);
  });
});

test.describe("round 2: the default view, the markers, the speech bubbles", () => {
  test.setTimeout(300_000);

  // Stage 6B premise (coordinator-approved option A): the default camera holds the pods of its own floor;
  // the other floors are under its slab, their banners hidden, and the tower in section shows them all
  // (round 3 below). Rugs are read in world space: each pod's group stands on its floor.
  test("with the attract loop running, the default camera still holds every pod of its floor 20 s after the intro", async ({ page }) => {
    await enter(page, { attract: true });
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setDisplayPreset("lead"));
    const { overview: OVERVIEW_POSITION, defaultFloor } = await appConstants(page);
    const n = await podCount(page);
    // The attract loop is on: a mission plays by itself. The camera must not go anywhere for it.
    await expect.poll(() => page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); return { auto: s.autoPilot, playback: s.playback }; }), { timeout: 60_000 }).toMatchObject({ auto: true, playback: "running" });
    await page.waitForTimeout(20_000);
    const d = await scene(page);
    expect(d.preset).toBe("executive-overview");
    expect(d.following).toBe(false);
    expect(d.subject).toBeNull();
    expect(Math.hypot(d.position[0] - OVERVIEW_POSITION[0], d.position[1] - OVERVIEW_POSITION[1], d.position[2] - OVERVIEW_POSITION[2]), `camera stayed at the overview, is at ${d.position.map((v) => v.toFixed(1)).join(", ")}`).toBeLessThan(0.8);
    // Every pod of the default floor identifiable: part of its rug in the frame, its banner readable.
    const rugs = await rugsOf(page);
    expect(rugs).toHaveLength(n);
    const mine = rugs.filter((r) => r.floor === defaultFloor);
    expect(mine.length).toBeGreaterThan(0);
    expect(await rugsOffScreen(page, mine)).toEqual([]);
    await expect(page.locator("[data-testid^=pod-banner-]")).toHaveCount(n);
    for (const r of mine) await expect(page.getByTestId(`pod-banner-${r.id}`), `banner of ${r.id}`).toBeVisible();
    await capture(page, "attract-default-20s");
  });

  test("digital workers wear a kind halo and emblem that follow them; humans none; nothing is drawn for a hidden figure", async ({ page }) => {
    await enter(page);
    // Premise (Stage 6B r2, "tầng nào ra tầng đó"): a floor not drawn in full has no figures on show, so its
    // digital workers carry no halo, stem or emblem. One badge set per floor in full view (KindBadges): the
    // instances are the digital workers on the floors in full view, from the building's one floor rule.
    // Gate 6B blind review ("a ring under every desk reads as clutter"): of those, a halo is DRAWN only for the
    // person in focus or in the story (markerRules.inFocus), so none at rest, and the focused worker's alone.
    const countsOf = () => page.evaluate(async () => {
      const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
      const fv = await load("/src/scene/building/floorView.ts");
      const levels = await load("/src/engine/levels.ts");
      const view = (fv.currentFloorView as () => { show: Record<number, string> })();
      const floorOf = levels.floorOf as (y: number) => number;
      const s = window.__livingEnterpriseStore!.getState();
      const scene = window.__livingEnterpriseScene!;
      const count = (name: string) => { let n = 0; scene.traverse((o) => { if (o.name === name) n += (o as THREE.InstancedMesh).count; }); return n; };
      const drawn: string[] = [];
      scene.traverse((o) => {
        if (o.name !== "kind-halo" || !o.visible) return;
        const halo = o as THREE.InstancedMesh;
        const ids = halo.parent!.userData.ids as string[];
        const m = halo.matrixWorld.clone();
        for (let i = 0; i < halo.count; i++) { halo.getMatrixAt(i, m); if (m.elements[0] !== 0) drawn.push(ids[i]); }
      });
      const inView = s.workers.filter((w) => view.show[floorOf(w.workstation.position[1] ?? 0)] === "full").length;
      return { digital: s.workers.length, inView, humans: s.humans.length, halo: count("kind-halo"), fill: count("kind-halo-fill"), stem: count("kind-stem"), drawn };
    });
    const counts = await countsOf();
    console.log(`kind halos: ${counts.halo} placed for ${counts.inView} digital workers on floors in full view (${counts.digital} in all), ${counts.drawn.length} drawn at rest`);
    expect(counts.inView).toBeGreaterThan(0);
    expect(counts.halo).toBe(counts.inView);
    expect(counts.fill).toBe(counts.inView);
    expect(counts.stem).toBe(counts.inView);
    expect(counts.drawn, "no halo under every desk at rest").toEqual([]);
    expect(counts.humans).toBeGreaterThan(0);
    await capture(page, "markers-default-view");
    // Close on one AI worker and one person: the stranger's test is these two frames.
    const pair = await page.evaluate(() => {
      const s = window.__livingEnterpriseStore!.getState();
      return { ai: s.workers.find((w) => w.kind === "ai")!.id, human: s.humans[0].id };
    });
    await page.evaluate((id) => window.__livingEnterpriseStore!.getState().focusWorker(id), pair.ai);
    await page.waitForTimeout(2500);
    await settled(page);
    expect((await countsOf()).drawn, "the focused worker's halo, and only theirs").toEqual([pair.ai]);
    await capture(page, "markers-ai-closeup");
    await page.evaluate((id) => window.__livingEnterpriseStore!.getState().focusWorker(id), pair.human);
    await page.waitForTimeout(2500);
    await settled(page);
    await capture(page, "markers-human-closeup");
    await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.selectWorker(null); s.setPanelOpen(false); s.setCameraPreset("executive-overview"); });
    // Walk the hero mission: whoever a column hides from the camera has no emblem, halo or tag drawn.
    const hero = await heroTimes(page);
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); }, hero.id);
    let checked = 0;
    for (let t = 0; t <= hero.durationMs; t += Math.round(hero.durationMs / 12)) {
      await seekTo(page, t);
      await page.waitForTimeout(150);
      const d = await scene(page);
      for (const id of d.hidden) {
        await expect(page.getByTestId(`nameplate-${id}`)).toBeHidden();
        checked++;
      }
    }
    console.log(`hidden-figure checks: ${checked} tag(s) confirmed hidden across the mission`);
  });

  test("a speech bubble sits on its speaker's head, tail pointing at them, never covering them", async ({ page }) => {
    await enter(page);
    const hero = await heroTimes(page);
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.setCameraPreset("follow-workflow"); }, hero.id);
    const origin = (await page.getByTestId("office-canvas").boundingBox())!;
    let bubbles = 0;
    let captured = false;
    for (let t = 0; t <= hero.durationMs && bubbles < 6; t += 4000) {
      await seekTo(page, t);
      await page.waitForTimeout(120);
      const ids = await page.evaluate(() => [...document.querySelectorAll('[data-testid^="speech-"]:not([data-testid^="speech-tail-"])')]
        .filter((el) => (el.closest(".nameplate-hit") as HTMLElement | null)?.style.visibility === "visible")
        .map((el) => el.getAttribute("data-testid")!.slice("speech-".length)));
      if (ids.length === 0) continue;
      // Let the camera settle on the beat before measuring (and before the capture).
      await page.waitForTimeout(1800);
      // One read for everything, so the head position and the card rects come from the same frame.
      const measured = await page.evaluate(async (who) => {
        // Every person on screen this frame, from the projector itself (Gate 6B: a bubble never covers a person).
        const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
        const proj = await load("/src/scene/NameplateProjector.tsx") as { onScreen: { heads: { id: string; l: number; t: number; r: number; b: number }[] } };
        const faces = proj.onScreen.heads.map((h) => ({ ...h }));
        return who.map((id) => {
          const card = document.querySelector<HTMLElement>(`[data-testid="nameplate-${id}"]`);
          const tail = document.querySelector<HTMLElement>(`[data-testid="speech-tail-${id}"]`);
          const head = window.__le_scene!.heads[id];
          if (!card || !tail || !head || card.style.visibility !== "visible") return null;
          const c = card.getBoundingClientRect();
          const t = tail.getBoundingClientRect();
          return { id, card: { x: c.left, y: c.top, width: c.width, height: c.height }, tailX: t.left + t.width / 2, head, up: card.dataset.tail === "up", faces };
        });
      }, ids);
      for (const m of measured) {
        if (!m) continue;
        const { id, card } = m;
        const headX = m.head[0] + origin.x;
        const headY = m.head[1] + origin.y;
        expect(Math.abs(m.tailX - headX), `${id}: tail x ${m.tailX.toFixed(0)} vs head x ${headX.toFixed(0)}`).toBeLessThanOrEqual(24);
        if (m.up) expect(card.y, `${id}: bubble below the head has its tail on top`).toBeGreaterThanOrEqual(headY - 12);
        else expect(card.y + card.height, `${id}: bubble bottom ${(card.y + card.height).toFixed(0)} is above the head at ${headY.toFixed(0)}`).toBeLessThanOrEqual(headY + 12);
        // The speaker's head is not under the bubble.
        const covers = headX >= card.x && headX <= card.x + card.width && headY >= card.y && headY <= card.y + card.height;
        expect(covers, `${id}: the bubble covers the speaker's head`).toBe(false);
        // Nor anyone else's face (rects are stage px; the card is page px). 2 px slack for the scale and rounding.
        const under = m.faces.filter((f) => f.l + origin.x < card.x + card.width - 2 && f.r + origin.x > card.x + 2 && f.t + origin.y < card.y + card.height - 2 && f.b + origin.y > card.y + 2).map((f) => f.id);
        expect(under, `${id}: the bubble covers a person's face`).toEqual([]);
        bubbles++;
        if (!captured) { await capture(page, "speech-on-speaker"); captured = true; }
      }
    }
    console.log(`speech bubbles measured: ${bubbles}`);
    expect(bubbles).toBeGreaterThan(0);
  });
});

/** Two more rendered frames: every marker has then been placed for the current time (SwiftShader draws about one frame a second). */
async function framesLater(page: Page, n = 2): Promise<void> {
  const start = (await scene(page)).frame;
  await expect.poll(() => scene(page).then((d) => d.frame), { timeout: 30_000, intervals: [100] }).toBeGreaterThanOrEqual(start + n);
}

/** Screen height in px of a seated figure at a desk (head top 1.42 m above its own floor), for the live camera. */
async function figureHeights(page: Page): Promise<{ id: string; x: number; y: number; h: number }[]> {
  return page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    const camera = window.__livingEnterpriseCamera!;
    camera.updateMatrixWorld();
    const v = camera.position.clone();
    const px = (x: number, y: number, z: number) => { v.set(x, y, z).project(camera); return [(v.x * 0.5 + 0.5) * innerWidth, (0.5 - v.y * 0.5) * innerHeight]; };
    return [...s.workers, ...s.humans].map((p) => { const [x, y, z] = p.workstation.position; const head = px(x, y + 1.42, z); const feet = px(x, y, z); return { id: p.id, x: head[0], y: head[1], h: feet[1] - head[1] }; });
  });
}

/** The stage left clear by the chrome as laid out right now (measured from the DOM, not copied numbers). */
async function stageChrome(page: Page): Promise<{ left: number; top: number; bottom: number }> {
  return page.evaluate(() => {
    const box = (id: string) => document.querySelector(`[data-testid="${id}"]`)?.getBoundingClientRect() ?? null;
    const rail = box("nav-rail");
    const top = ["header", "kpi-bar"].map(box).filter((r): r is DOMRect => r !== null && r.height > 0);
    const timeline = box("timeline-bar");
    return { left: rail?.right ?? 0, top: Math.max(0, ...top.map((r) => r.bottom)), bottom: timeline?.top ?? innerHeight };
  });
}

/** Everyone seated in a pod led by one of `leads` (the lead and the digital workers reporting to them). */
async function podPeople(page: Page, leads: string[]): Promise<string[]> {
  return page.evaluate((ids) => {
    const s = window.__livingEnterpriseStore!.getState();
    return [...ids, ...s.workers.filter((w) => w.supervisorId && ids.includes(w.supervisorId)).map((w) => w.id)];
  }, leads);
}

test.describe("round 3: the default camera, the markers on their owners, the banners", () => {
  test.setTimeout(300_000);

  // Stage 6B premise (coordinator-approved option A): the default camera is the one-floor hero view, so it
  // holds the hero pods at hero size and every pod of its floor; every desk of every floor is held by the
  // tower in section, at the section's own figure floor.
  test("the default camera holds the hero pods at hero size (80–150 px) and every pod of its floor identifiable; the tower in section holds every desk and rug of every floor", async ({ page }) => {
    await enter(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setDisplayPreset("lead"));
    const { minFigurePx, maxFigurePx, sectionMinFigurePx, heroPods, defaultFloor } = await appConstants(page);
    const n = await podCount(page);
    const people = await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); return s.workers.length + s.humans.length; });
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("executive-overview"));
    await settled(page);
    const vp = page.viewportSize()!;
    const chrome = await stageChrome(page);
    console.log(`chrome: rail ${chrome.left.toFixed(0)} px, top band ${chrome.top.toFixed(0)} px, timeline at ${chrome.bottom.toFixed(0)} px`);
    const onStage = (f: { id: string; x: number; y: number; h: number }, floorPx: number, label: string) => {
      expect(f.x, `${label}: ${f.id} is on the stage`).toBeGreaterThan(chrome.left);
      expect(f.x, `${label}: ${f.id} is on the stage`).toBeLessThan(vp.width);
      expect(f.y, `${label}: ${f.id} is below the header band`).toBeGreaterThan(chrome.top);
      expect(f.y + f.h, `${label}: ${f.id} is above the timeline`).toBeLessThan(chrome.bottom);
      expect(f.h, `${label}: ${f.id} is ${f.h.toFixed(1)} px tall`).toBeGreaterThanOrEqual(floorPx * (vp.height / 900));
    };
    const figures = await figureHeights(page);
    expect(figures).toHaveLength(people);
    const heroes = new Set(await podPeople(page, heroPods));
    const hero = figures.filter((f) => heroes.has(f.id));
    expect(hero.length).toBeGreaterThan(heroPods.length);
    for (const f of hero) onStage(f, minFigurePx, "default");
    for (const f of hero) expect(f.h, `default: ${f.id} is hero size, not a close-up`).toBeLessThanOrEqual(maxFigurePx * (vp.height / 900));
    const rugs = await rugsOf(page);
    expect(rugs).toHaveLength(n);
    const mine = rugs.filter((r) => r.floor === defaultFloor);
    expect(await rugsOffScreen(page, mine), "pods of the default floor with no part of their rug in frame").toEqual([]);
    // Every banner of the floor hangs over its pod with a leader line down to the rug, none overlapping another.
    await expect(page.locator("[data-testid^=pod-banner-]")).toHaveCount(n);
    const boxes: { x: number; y: number; width: number; height: number }[] = [];
    for (const { id } of mine) {
      const b = page.getByTestId(`pod-banner-${id}`);
      await expect(b, `banner of ${id}`).toBeVisible();
      await expect(page.getByTestId(`pod-leader-${id}`), `leader line of ${id}`).toBeVisible();
      boxes.push((await b.boundingBox())!);
    }
    for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i];
      const b = boxes[j];
      expect(a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height, `banners ${i} and ${j} overlap`).toBe(false);
    }
    console.log(`default: hero figures ${Math.min(...hero.map((f) => f.h)).toFixed(0)}–${Math.max(...hero.map((f) => f.h)).toFixed(0)} px; banners ${boxes.map((b) => `${b.x.toFixed(0)},${b.y.toFixed(0)} ${b.width.toFixed(0)}×${b.height.toFixed(0)}`).join(" · ")}`);
    await capture(page, "r3-default-view");

    // The tower in section: every desk of every floor on the stage, every rug in frame.
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("tower-section"));
    await settled(page);
    const section = await figureHeights(page);
    for (const f of section) onStage(f, sectionMinFigurePx, "tower-section");
    for (const [x, y, z] of await ndc(page, (await rugsOf(page)).map((r) => r.at))) { expect(Math.abs(x)).toBeLessThan(1); expect(Math.abs(y)).toBeLessThan(1); expect(z).toBeLessThan(1); }
    console.log(`tower-section: smallest figure ${Math.min(...section.map((f) => f.h)).toFixed(0)} px`);
    await capture(page, "r3-tower-section");
  });

  test("one follow marker, and every floor marker within 0.6 m of the figure it belongs to, across the hero mission", async ({ page }) => {
    await enter(page);
    const hero = await heroTimes(page);
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.setCameraPreset("follow-workflow"); }, hero.id);
    let checks = 0;
    for (let t = 0; t <= hero.durationMs; t += Math.round(hero.durationMs / 14)) {
      await seekTo(page, t);
      await framesLater(page);
      const r = await page.evaluate(() => {
        const sc = window.__livingEnterpriseScene!;
        const s = window.__livingEnterpriseStore!.getState();
        const world = (o: THREE.Object3D): [number, number] => { const v = o.getWorldPosition(o.position.clone()); return [v.x, v.z]; };
        let followMarkers = 0;
        sc.traverse((o) => { if (o.name === "follow-marker") followMarkers++; });
        const fm = sc.getObjectByName("follow-marker")!;
        const subject = window.__le_scene!.subject;
        const owner = subject ? sc.getObjectByName(`worker-${subject}`) : undefined;
        const follow = fm.visible && owner ? Math.hypot(fm.position.x - world(owner)[0], fm.position.z - world(owner)[1]) : null;
        const headRings = s.humans.map((h) => { const ring = sc.getObjectByName(`pod-${h.id}`)?.getObjectByName("pod-head-ring"); const g = sc.getObjectByName(`worker-${h.id}`); return ring && g ? { id: h.id, d: Math.hypot(ring.position.x - world(g)[0], ring.position.z - world(g)[1]) } : null; });
        // One halo set per floor in full view (KindBadges): instance i of a set is its group's `userData.ids[i]`,
        // so each halo is matched to its own figure, in plan and in height (on that figure's floor).
        const halos: ({ id: string; d: number; dy: number } | null)[] = [];
        sc.traverse((o) => {
          if (o.name !== "kind-halo") return;
          const halo = o as THREE.InstancedMesh;
          const ids = halo.parent!.userData.ids as string[];
          const m = halo.matrixWorld.clone();
          for (let i = 0; i < halo.count; i++) {
            halo.getMatrixAt(i, m);
            if (m.elements[0] === 0) { halos.push(null); continue; }
            m.premultiply(halo.matrixWorld);
            const e = m.elements;
            const g = sc.getObjectByName(`worker-${ids[i]}`);
            const gy = g ? g.getWorldPosition(g.position.clone()).y : 0;
            halos.push(g ? { id: ids[i], d: Math.hypot(e[12] - world(g)[0], e[14] - world(g)[1]), dy: Math.abs(e[13] - gy) } : null);
          }
        });
        return { t: s.tMs, followMarkers, subject, follow, headRings, halos };
      });
      expect(r.followMarkers, `follow markers at ${r.t}`).toBe(1);
      if (r.follow !== null) { expect(r.follow, `follow marker vs ${r.subject} at ${r.t}`).toBeLessThanOrEqual(0.6); checks++; }
      for (const x of r.headRings) if (x) { expect(x.d, `pod ring vs ${x.id} at ${r.t}`).toBeLessThanOrEqual(0.6); checks++; }
      for (const x of r.halos) if (x) {
        expect(x.d, `kind halo vs ${x.id} at ${r.t}`).toBeLessThanOrEqual(0.6);
        expect(x.dy, `kind halo of ${x.id} on its figure's floor at ${r.t}`).toBeLessThanOrEqual(0.1);
        checks++;
      }
    }
    console.log(`marker-on-owner checks: ${checks}`);
    expect(checks).toBeGreaterThan(100);
  });

  test("a packet in flight reads from sender to receiver: mid-route, both ends on the stage", async ({ page }) => {
    await enter(page);
    const hero = await heroTimes(page);
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.setCameraPreset("follow-workflow"); }, hero.id);
    // Find the moment the head is 0.4–0.6 along the arc.
    let found: number | null = null;
    for (let dt = 400; dt <= 6000 && found === null; dt += 200) {
      await seekTo(page, hero.handoff.t + dt);
      await framesLater(page, 1);
      const u = (await scene(page)).streamHead;
      if (u !== null && u >= 0.4 && u <= 0.6) found = u;
    }
    expect(found, "a moment with the stream head mid-arc").not.toBeNull();
    await expect.poll(() => scene(page).then((d) => d.shot), { timeout: 30_000 }).toBe(`handoff|${hero.handoff.from}|${hero.handoff.to}`);
    await settled(page);
    const vp = page.viewportSize()!;
    const ends = (await figureHeights(page)).filter((f) => f.id === hero.handoff.from || f.id === hero.handoff.to);
    for (const f of ends) {
      expect(f.x, `${f.id} is on the stage`).toBeGreaterThan(0);
      expect(f.x, `${f.id} is on the stage`).toBeLessThan(vp.width);
      expect(f.y, `${f.id} is on the stage`).toBeGreaterThan(0);
      expect(f.y + f.h, `${f.id} is on the stage`).toBeLessThan(vp.height);
    }
    console.log(`packet at u=${found!.toFixed(2)}; ends ${ends.map((f) => `${f.id} ${f.h.toFixed(0)} px`).join(", ")}`);
    await capture(page, "r3-stream-midflight");
  });
});
