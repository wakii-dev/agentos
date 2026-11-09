/**
 * Shared helpers of the scene lane (e2e/scene.spec.ts, e2e/scene-figures.spec.ts): entering the office past the intro,
 * captures, the DEV readouts (`window.__le_scene`, the store), projections and the measured chrome. Split out of
 * scene.spec.ts for the 800-line test budget (G5); no test of its own.
 */
import { expect, type Page } from "@playwright/test";
import { copyFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import type * as THREE from "three";
import type { SceneDebug } from "../../src/scene/sceneDebug";

export const OUT = "test-results/scene";
/** Playwright empties test-results at the start of EVERY run, other runs' included: keep a copy outside it (repo tmp/, gitignored). Round 3 captures. */
export const KEEP = resolve(process.cwd(), "../../tmp/le-hero-r3b/scene-lane");

export async function capture(page: Page, name: string): Promise<void> {
  mkdirSync(OUT, { recursive: true });
  mkdirSync(KEEP, { recursive: true });
  const file = `${OUT}/${name}.png`;
  await page.screenshot({ path: file });
  copyFileSync(file, `${KEEP}/${name}.png`);
}

export function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  return errors;
}

/** Past the intro, through the store (SwiftShader can block the main thread for the whole intro). The attract loop is off unless asked for. */
export async function enter(page: Page, opts: { attract?: boolean } = {}): Promise<void> {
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

export const scene = (page: Page) => page.evaluate(() => JSON.parse(JSON.stringify(window.__le_scene)) as SceneDebug);

/** Where a person sits, from the store. */
export async function seatOf(page: Page, id: string): Promise<[number, number, number]> {
  return page.evaluate((who) => {
    const s = window.__livingEnterpriseStore!.getState();
    const p = [...s.workers, ...s.humans].find((x) => x.id === who);
    if (!p) throw new Error(`no person ${who}`);
    return p.workstation.position;
  }, id);
}

export const dist2 = (a: readonly number[], b: readonly number[]) => Math.hypot(a[0] - b[0], a[2] - b[2]);

/** Mean luminance (0..255) of the centre of the stage, measured on a real capture decoded in the page. */
export async function centreBrightness(page: Page): Promise<number> {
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

export interface HeroTimes { id: string; durationMs: number; handoff: { t: number; from: string; to: string }; approval: { t: number; stepId: string; approver?: string } }

/** The hero mission's moments, read from the script at runtime: a digital worker's handoff and the approval gate. */
export async function heroTimes(page: Page): Promise<HeroTimes> {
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

export async function seekTo(page: Page, tMs: number): Promise<void> {
  await page.evaluate((t) => window.__livingEnterpriseStore!.getState().seek(t), tMs);
}

/** Where the rendered camera is now, and the frame count. Not `__le_scene.position`: that is CameraControls' goal (getPosition's end value), already at the preset while the camera is still flying there. */
export const liveCamera = (page: Page) => page.evaluate(() => ({ frame: window.__le_scene!.frame, position: window.__livingEnterpriseCamera!.position.toArray() }));

/** Wait until the camera has stopped moving: two reads at least three rendered frames apart within 2 cm (SwiftShader can take over a second per frame, so wall-clock alone proves nothing). */
export async function settled(page: Page): Promise<void> {
  await expect.poll(async () => {
    const a = await liveCamera(page);
    await expect.poll(() => scene(page).then((d) => d.frame), { timeout: 20_000, intervals: [100] }).toBeGreaterThanOrEqual(a.frame + 3);
    const b = await liveCamera(page);
    return Math.hypot(a.position[0] - b.position[0], a.position[1] - b.position[1], a.position[2] - b.position[2]);
  }, { timeout: 40_000, intervals: [200] }).toBeLessThan(0.02);
}

/** The followed person's pool of light on the floor (FollowMarker.tsx, rings slice): lit, and where. */
export async function followMarker(page: Page): Promise<{ visible: boolean; x: number; z: number }> {
  return page.evaluate(() => {
    const g = window.__livingEnterpriseScene!.getObjectByName("follow-pool");
    if (!g) throw new Error("no follow pool in the scene");
    return { visible: g.visible, x: g.position.x, z: g.position.z };
  });
}

/**
 * What marks people on the floor, as drawn (rings slice): any ring still drawn (a ring geometry, or one of the removed
 * markers by name), and the owners of the lit soft pools (FollowMarker.tsx, each floor's `userData.ids`).
 */
export async function floorMarks(page: Page): Promise<{ rings: string[]; pools: string[] }> {
  return page.evaluate(() => {
    const removed = /^(kind-halo|kind-halo-fill|automation-ring|pod-head-rings-\d|follow-marker)$/;
    const rings: string[] = [];
    const pools: string[] = [];
    window.__livingEnterpriseScene!.traverse((o) => {
      let shown = true;
      for (let x: THREE.Object3D | null = o; x; x = x.parent) if (!x.visible) shown = false;
      const m = o as THREE.InstancedMesh;
      if (!shown || !m.isMesh || (m.isInstancedMesh && m.count === 0)) return;
      if (m.geometry?.type === "RingGeometry" || removed.test(o.name)) rings.push(o.name || m.geometry.type);
      if (/^soft-pool-floor-\d$/.test(o.name)) pools.push(...(o.userData.ids as string[]).slice(0, m.count));
    });
    return { rings, pools };
  });
}

/** The progress bars as drawn this frame (progressBar/ProgressBars.tsx `barsOnScreen`, DEV), stage px. */
export interface BarDrawn { id: string; floor: number; level: number; wanted: boolean; fill: number | null; l: number; t: number; r: number; b: number; hDevicePx: number; headTop: number }
export async function barsNow(page: Page): Promise<BarDrawn[]> {
  // From the scene graph (the layer's group), not a module import: a dynamic import can load a second copy of the module.
  return page.evaluate(() => JSON.parse(JSON.stringify(window.__livingEnterpriseScene!.getObjectByName("progress-bars")?.userData.onScreen?.bars ?? [])));
}

/** Normalised device coordinates of a world point for the live camera; |x|,|y| ≤ 1 means on screen. */
export async function ndc(page: Page, points: [number, number, number][]): Promise<[number, number, number][]> {
  return page.evaluate((pts) => {
    const camera = window.__livingEnterpriseCamera!;
    camera.updateMatrixWorld();
    const v = camera.position.clone();
    return pts.map(([x, y, z]) => { v.set(x, y, z).project(camera); return [v.x, v.y, v.z] as [number, number, number]; });
  }, points);
}

/** App constants the assertions are tied to, read at runtime from the dev server's own modules (never copied here). */
export interface AppConstants { overview: [number, number, number]; podReachM: number; minFigurePx: number; maxFigurePx: number; sectionMinFigurePx: number; heroPods: string[]; backdropPods: string[]; defaultFloor: number }
export async function appConstants(page: Page): Promise<AppConstants> {
  return page.evaluate(async () => {
    const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
    const presets = await load("/src/engine/presets.ts");
    const pods = await load("/src/demo/pods.ts");
    const pose = (presets.PRESET_POSE as Record<string, { position: [number, number, number] }>)["executive-overview"];
    return {
      overview: pose.position, podReachM: pods.POD_REACH_M as number, minFigurePx: presets.DEFAULT_FRAME_MIN_FIGURE_PX as number, maxFigurePx: presets.DEFAULT_FRAME_MAX_FIGURE_PX as number,
      sectionMinFigurePx: presets.SECTION_MIN_FIGURE_PX as number, heroPods: [...(presets.HERO_PODS as string[])], backdropPods: [...(presets.HERO_BACKDROP_PODS as string[])],
      defaultFloor: (presets.PRESET_FLOOR as Record<string, number>)["executive-overview"],
    };
  });
}

/**
 * Every pod's rug centre in WORLD space, with its floor (Stage 6B: each pod's marker group stands on its
 * floor, so a rug's local position is relative to that floor; src/scene/PodMarkers.tsx).
 */
export async function rugsOf(page: Page): Promise<{ id: string; floor: number; at: [number, number, number]; corners: [number, number, number][] }[]> {
  return page.evaluate(() => (window.__livingEnterpriseScene!.getObjectByName("pods")?.children ?? []).map((g) => {
    const rug = g.children[0];
    const v = rug.getWorldPosition(rug.position.clone());
    const { w = 0, d = 0 } = rug.userData as { w?: number; d?: number };
    const corners = [[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([sx, sz]) => [v.x + sx * w / 2, v.y, v.z + sz * d / 2] as [number, number, number]);
    return { id: g.name.replace(/^pod-/, ""), floor: Number(g.userData.floor), at: [v.x, v.y, v.z] as [number, number, number], corners };
  }));
}

/** Pods with no part of their rug (centre or a corner) on screen: they cannot be told apart from the default view. */
export async function rugsOffScreen(page: Page, rugs: { id: string; at: [number, number, number]; corners: [number, number, number][] }[]): Promise<string[]> {
  const off: string[] = [];
  for (const r of rugs) {
    const seen = await ndc(page, [r.at, ...r.corners]);
    if (!seen.some(([x, y, z]) => Math.abs(x) < 1 && Math.abs(y) < 1 && z < 1)) off.push(r.id);
  }
  return off;
}
/** One pod per person on the floor (src/scene/defaultFrame.test.ts): the count comes from the store. */
// One pod per person who leads a team: the front desk at reception (R-22) leads nobody and has no pod.
export const podCount = (page: Page) => page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); return s.humans.filter((h) => s.workers.some((w) => w.supervisorId === h.id)).length; });

/** The work packets as the scene draws them (src/scene/packets/debug.ts, hung on `window.__le_scene.packets`). */
export interface Packets { count: number; mission: number; ambient: number; positions: [number, number, number][]; keys: string[]; route: [number, number][] | null; routeKey: string | null; head: number | null }
export const packets = (page: Page) => page.evaluate(() => JSON.parse(JSON.stringify((window.__le_scene as unknown as { packets: unknown }).packets)) as Packets);

/** Distance from a plan point to a polyline, and how far along it (metres) the nearest point is. */
export function onRoute(route: [number, number][], x: number, z: number): { off: number; along: number } {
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
export const missionLinks = (page: Page) => page.evaluate(() => window.__livingEnterpriseStore!.getState().snapshot.links.filter((l) => !l.ambient).length);

/**
 * Leads of the pods on the floor the default camera stands on (Stage 6B premise, coordinator-approved: the
 * default view is the owner's one-floor, eye-level hero view; the pods of the other floors are under its
 * slab and their banners hidden; all of them show in the tower-in-section preset). Read from the app.
 */
export async function podsOnDefaultFloor(page: Page): Promise<string[]> {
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

/** Two more rendered frames: every marker has then been placed for the current time (SwiftShader draws about one frame a second). */
export async function framesLater(page: Page, n = 2): Promise<void> {
  const start = (await scene(page)).frame;
  await expect.poll(() => scene(page).then((d) => d.frame), { timeout: 30_000, intervals: [100] }).toBeGreaterThanOrEqual(start + n);
}

/**
 * Screen height in px of a seated figure at a desk, for the live camera: feet to the top of its head, the head centre
 * `HEAD_Y[build]` (src/scene/anchors.ts, read from the dev server) and the top 0.12 m over it, as
 * src/scene/defaultFrame.test.ts measures it. A copied 1.42 m for everyone overstated a "b" build (scale 0.97, top
 * about 1.38 m) by 3 % (the rig measured seated: scalp top 1.389 m for "b", 1.432 m for "a"): h_cfo, a "b", read 151.2 px against the 150 px band.
 */
export async function figureHeights(page: Page): Promise<{ id: string; x: number; y: number; h: number }[]> {
  return page.evaluate(async () => {
    const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
    const HEAD_Y = (await load("/src/scene/anchors.ts")).HEAD_Y as Record<string, number>;
    const s = window.__livingEnterpriseStore!.getState();
    const camera = window.__livingEnterpriseCamera!;
    camera.updateMatrixWorld();
    const v = camera.position.clone();
    const px = (x: number, y: number, z: number) => { v.set(x, y, z).project(camera); return [(v.x * 0.5 + 0.5) * innerWidth, (0.5 - v.y * 0.5) * innerHeight]; };
    return [...s.workers, ...s.humans].map((p) => { const [x, y, z] = p.workstation.position; const head = px(x, y + HEAD_Y[p.look.build] + 0.12, z); const feet = px(x, y, z); return { id: p.id, x: head[0], y: head[1], h: feet[1] - head[1] }; });
  });
}

/** The stage left clear by the chrome as laid out right now (measured from the DOM, not copied numbers). */
export async function stageChrome(page: Page): Promise<{ left: number; top: number; bottom: number }> {
  return page.evaluate(() => {
    const box = (id: string) => document.querySelector(`[data-testid="${id}"]`)?.getBoundingClientRect() ?? null;
    const rail = box("nav-rail");
    const top = ["header", "kpi-bar"].map(box).filter((r): r is DOMRect => r !== null && r.height > 0);
    const timeline = box("timeline-bar");
    return { left: rail?.right ?? 0, top: Math.max(0, ...top.map((r) => r.bottom)), bottom: timeline?.top ?? innerHeight };
  });
}

/** Everyone seated in a pod led by one of `leads` (the lead and the digital workers reporting to them). */
export async function podPeople(page: Page, leads: string[]): Promise<string[]> {
  return page.evaluate((ids) => {
    const s = window.__livingEnterpriseStore!.getState();
    return [...ids, ...s.workers.filter((w) => w.supervisorId && ids.includes(w.supervisorId)).map((w) => w.id)];
  }, leads);
}
