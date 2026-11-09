/**
 * Scene lane, second half (split out of e2e/scene.spec.ts for the 800-line test budget, G5): the default camera and the
 * markers on their owners (round 3), the uniformed digital workers with their status LEDs, and the progress bars of the
 * rings slice. Same DEV hooks and helpers (e2e/helpers/scene.ts).
 */
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import type * as THREE from "three";
import {
  capture,
  collectErrors,
  enter,
  scene,
  heroTimes,
  seekTo,
  settled,
  floorMarks,
  ndc,
  appConstants,
  rugsOf,
  rugsOffScreen,
  podCount,
  framesLater,
  figureHeights,
  stageChrome,
  podPeople,
} from "./helpers/scene";

test.describe("round 3: the default camera, the markers on their owners, the banners", () => {
  test.setTimeout(300_000);

  // Stage 6B premise (coordinator-approved option A): the default camera is the one-floor hero view, so it
  // holds the hero pods at hero size and every pod of its floor; every desk of every floor is held by the
  // tower in section, at the section's own figure floor.
  test("the default camera holds the hero pods at hero size (80–150 px) and every pod of its floor identifiable; the tower in section holds every desk and rug of every floor", async ({ page }) => {
    await enter(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setDisplayPreset("lead"));
    const { minFigurePx, maxFigurePx, sectionMinFigurePx, heroPods, backdropPods, defaultFloor } = await appConstants(page);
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
    // The hero group's and the backdrop's banners hang over their pods with a leader line down to the rug (the floor's
    // other pods show theirs when they fit, final-look), none overlapping another.
    await expect(page.locator("[data-testid^=pod-banner-]")).toHaveCount(n);
    const boxes: { x: number; y: number; width: number; height: number }[] = [];
    const must = new Set([...heroPods, ...backdropPods]);
    for (const { id } of mine) {
      const b = page.getByTestId(`pod-banner-${id}`);
      if (!must.has(id) && !(await b.isVisible())) continue;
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

  // rings slice: was "one follow marker, and every floor marker within 0.6 m…". The follow marker is now the follow
  // pool; the lead's ring and the kind halos are gone, so the per-owner checks run on the pools and the progress bars.
  test("one follow pool, and every pool and bar on the figure it belongs to, across the hero mission", async ({ page }) => {
    await enter(page);
    const hero = await heroTimes(page);
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.setCameraPreset("follow-workflow"); }, hero.id);
    let checks = 0;
    let bars = 0;
    for (let t = 0; t <= hero.durationMs; t += Math.round(hero.durationMs / 14)) {
      await seekTo(page, t);
      // Past PersonFigure's longest pose hold (HOLD_FRAMES_LITE, 8): a figure off the near list is re-posed every few frames.
      await framesLater(page, 10);
      const r = await page.evaluate(() => {
        const sc = window.__livingEnterpriseScene!;
        const s = window.__livingEnterpriseStore!.getState();
        const world = (o: THREE.Object3D) => o.getWorldPosition(o.position.clone());
        let followPools = 0;
        sc.traverse((o) => { if (o.name === "follow-pool") followPools++; });
        const fp = sc.getObjectByName("follow-pool")!;
        const subject = window.__le_scene!.subject;
        const owner = subject ? sc.getObjectByName(`worker-${subject}`) : undefined;
        const follow = fp.visible && owner ? Math.hypot(fp.position.x - world(owner).x, fp.position.z - world(owner).z) : null;
        // Each floor's instanced mesh lists its owners in instance order (`userData.ids`, on the mesh for the pools, on
        // its group for the bars): every lit instance is matched to its own figure, in plan and in height.
        const marks: { what: string; id: string; d: number; dy: number }[] = [];
        sc.traverse((o) => {
          const pool = /^soft-pool-floor-\d$/.test(o.name);
          if (!pool && o.name !== "progress-bar") return;
          const m = o as THREE.InstancedMesh;
          if (!m.visible) return;
          const ids = (pool ? m.userData.ids : m.parent!.userData.ids) as string[];
          const mx = m.matrixWorld.clone();
          for (let i = 0; i < m.count; i++) {
            m.getMatrixAt(i, mx);
            if (mx.elements[0] === 0) continue;
            const e = mx.premultiply(m.matrixWorld).elements;
            const g = sc.getObjectByName(`worker-${ids[i]}`);
            if (!g) { marks.push({ what: pool ? "pool" : "bar", id: ids[i], d: Infinity, dy: Infinity }); continue; }
            const at = world(g);
            marks.push({ what: pool ? "pool" : "bar", id: ids[i], d: Math.hypot(e[12] - at.x, e[14] - at.z), dy: e[13] - at.y });
          }
        });
        return { t: s.tMs, followPools, subject, follow, marks };
      });
      expect(r.followPools, `follow pools at ${r.t}`).toBe(1);
      if (r.follow !== null) { expect(r.follow, `follow pool vs ${r.subject} at ${r.t}`).toBeLessThanOrEqual(0.6); checks++; }
      for (const x of r.marks) {
        expect(x.d, `${x.what} vs ${x.id} at ${r.t}`).toBeLessThanOrEqual(0.6);
        // A pool on the floor the figure stands on; a bar over its head (seated head 1.26–1.31 m, standing higher).
        if (x.what === "pool") expect(Math.abs(x.dy), `pool of ${x.id} on its figure's floor at ${r.t}`).toBeLessThanOrEqual(0.1);
        else { expect(x.dy, `bar of ${x.id} over its head at ${r.t}`).toBeGreaterThan(1.3); expect(x.dy).toBeLessThan(2.4); bars++; }
        checks++;
      }
    }
    console.log(`marker-on-owner checks: ${checks} (${bars} bars)`);
    expect(bars, "bars were drawn while the mission ran").toBeGreaterThan(0);
    expect(checks).toBeGreaterThan(20);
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


/**
 * led-figures (owner design sheet 2026-11-08): every digital worker is a real person in the DW uniform with status
 * LEDs; an automation worker sits on a chair like anyone and never leaves it (this replaced the KINDS stations: the
 * "no chair at an automation desk" and "a station on its seat" checks became "a chair at every desk" and "a seated
 * figure on its chair"). Read from the rendered scene graph (desk-seat instances, `worker-<id>`, the figures'
 * materials), the rules from the dev server's own modules.
 */
test.describe("led figures: digital workers are uniformed people with status LEDs", () => {
  test.setTimeout(300_000);

  test("a chair at every desk, every automation worker drawn seated on its own and never leaving it, through the hero mission", async ({ page }) => {
    const errors = collectErrors(page);
    await enter(page);
    const hero = await heroTimes(page);
    const check = (floor: number) => page.evaluate(async (f) => {
      const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
      const fv = await load("/src/scene/building/floorView.ts");
      const levels = await load("/src/engine/levels.ts");
      const lobby = await load("/src/demo/lobby.ts");
      const view = (fv.currentFloorView as () => { show: Record<number, string> })();
      const keepsZ = fv.keepsZ as (v: unknown, floor: number, z: number) => boolean;
      const floorOf = levels.floorOf as (y: number) => number;
      const s = window.__livingEnterpriseStore!.getState();
      const sc = window.__livingEnterpriseScene!;
      const people = [...s.workers, ...s.humans].filter((p) => floorOf(p.workstation.position[1] ?? 0) === f && p.id !== lobby.FRONT_DESK_ID && keepsZ(view, f, p.workstation.position[2]));
      const automation = people.filter((p) => "kind" in p && p.kind === "automation");
      const seatMesh = sc.getObjectByName(`desks-${f}`)?.getObjectByName("desk-seat") as THREE.InstancedMesh | undefined;
      const seats = seatMesh ? Array.from({ length: seatMesh.count }, (_, i) => {
        const m = seatMesh.matrixWorld.clone();
        seatMesh.getMatrixAt(i, m);
        const e = m.premultiply(seatMesh.matrixWorld).elements;
        return [e[12], e[14]] as [number, number];
      }) : [];
      const bad: string[] = [];
      // The seat stands 0.1 m in front of the seat origin (Workstation.tsx PARTS): within 0.35 m, and desks are further apart.
      for (const p of people) if (!seats.some(([x, z]) => Math.hypot(x - p.workstation.position[0], z - p.workstation.position[2]) <= 0.35)) bad.push(`${p.id}: no chair`);
      sc.traverse((o) => { if (o.name.startsWith("automation-station")) bad.push(`a station is drawn: ${o.name}`); });
      for (const p of automation) {
        const g = sc.getObjectByName(`worker-${p.id}`);
        if (!g) { bad.push(`${p.id}: no figure group`); continue; }
        let figure = false;
        g.traverse((o) => { if ((o as THREE.SkinnedMesh).isSkinnedMesh) figure = true; });
        if (!figure) bad.push(`${p.id}: no figure drawn`);
        const at = g.getWorldPosition(g.position.clone());
        if (Math.hypot(at.x - p.workstation.position[0], at.z - p.workstation.position[2]) > 0.05) bad.push(`${p.id}: left its chair`);
      }
      // rings slice: its progress is no longer a ring on the floor; it is the bar over its head while it processes (one
      // set per floor, its instances the floor's digital workers in order).
      const bars = (sc.getObjectByName(`progress-bars-floor-${f}`)?.userData.ids ?? []) as string[];
      for (const p of automation) if (!bars.includes(p.id)) bad.push(`${p.id}: no progress bar`);
      sc.traverse((o) => { if (o.name.startsWith("automation-ring")) bad.push(`a floor ring is drawn: ${o.name}`); });
      return { shown: view.show[f], people: people.length, automation: automation.length, chairs: seats.length, bad };
    }, floor);

    let automation = 0;
    for (const f of [0, 1, 2]) {
      await page.evaluate((p) => window.__livingEnterpriseStore!.getState().setCameraPreset(p as never), `floor-${f}`);
      await expect.poll(() => check(f).then((r) => r.shown), { timeout: 30_000 }).toBe("full");
      await framesLater(page, 2);
      const r = await check(f);
      console.log(`floor ${f}: ${r.people} desks, ${r.chairs} chairs, ${r.automation} automation workers seated`);
      expect(r.bad, `floor ${f}`).toEqual([]);
      expect(r.chairs).toBe(r.people);
      automation += r.automation;
    }
    expect(automation, "the demo has automation workers to check").toBeGreaterThan(0);

    // While the hero mission plays (its handoffs to an automation worker included), every one stays on its chair.
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.setCameraPreset("executive-overview"); }, hero.id);
    const defaultFloor = (await appConstants(page)).defaultFloor;
    for (let t = 0; t <= hero.durationMs; t += Math.round(hero.durationMs / 8)) {
      await seekTo(page, t);
      await framesLater(page, 1);
      expect((await check(defaultFloor)).bad, `at ${t} ms`).toEqual([]);
    }
    expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
  });

  test("the LEDs light in the status colour and nothing else, people wear none, and no emblem floats over a head", async ({ page }) => {
    const errors = collectErrors(page);
    await enter(page);
    const hero = await heroTimes(page);
    await page.evaluate((id) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.setCameraPreset("executive-overview"); }, hero.id);
    const read = () => page.evaluate(async () => {
      const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
      const labels = await load("/src/ui/labels.ts");
      const led = await load("/src/scene/figureShaderLed.ts");
      const store = await load("/src/engine/store.ts");
      const hexOf = labels.LED_STATE_HEX as Record<string, { hex: string; status: string }>;
      const ledRadiance = led.ledRadiance as (hex: string, lum: number) => THREE.Color;
      const ledOf = led.ledOf as (st: string) => { mode: string };
      const stateOf = store.selectWorkerState as (s: unknown, id: string) => string;
      const s = window.__livingEnterpriseStore!.getState();
      const sc = window.__livingEnterpriseScene!;
      const bad: string[] = [];
      const seen: Record<string, number> = {};
      let humans = 0;
      for (const p of [...s.workers, ...s.humans]) {
        const g = sc.getObjectByName(`worker-${p.id}`);
        let body: THREE.SkinnedMesh | null = null;
        g?.traverse((o) => { if ((o as THREE.SkinnedMesh).isSkinnedMesh && ((o as THREE.SkinnedMesh).material as THREE.Material).userData.figure) body = o as THREE.SkinnedMesh; });
        const mesh = body as THREE.SkinnedMesh | null;
        if (!mesh) continue;
        let shown = true;
        for (let o: THREE.Object3D | null = mesh; o; o = o.parent) if (!o.visible) shown = false;
        if (!shown) continue;
        const u = (mesh.material as THREE.Material).userData.figure as { led: { uLedColor: { value: THREE.Color }; uLed: { value: THREE.Vector4 } } | null };
        if (!("kind" in p)) { humans++; if (u.led) bad.push(`${p.id}: a person with LEDs`); continue; }
        if (!u.led) { bad.push(`${p.id}: no LEDs`); continue; }
        const st = stateOf(s, p.id);
        const want = ledRadiance(hexOf[st].hex, led.LED_PEAK as number);
        const got = u.led.uLedColor.value;
        if (Math.abs(got.r - want.r) + Math.abs(got.g - want.g) + Math.abs(got.b - want.b) > 1e-4) bad.push(`${p.id} ${st}: LED ${got.getHexString()} is not ${hexOf[st].hex}`);
        const mode = ["steady", "running", "pulse"][Math.round(u.led.uLed.value.x)];
        if (mode !== ledOf(st).mode) bad.push(`${p.id} ${st}: ${mode}, not ${ledOf(st).mode}`);
        seen[hexOf[st].status] = (seen[hexOf[st].status] ?? 0) + 1;
      }
      const floating: string[] = [];
      sc.traverse((o) => { if (/^emblem-|^kind-stem$/.test(o.name)) floating.push(o.name); });
      return { bad, seen, humans, floating };
    });
    const at = [hero.handoff.t + 1500, hero.approval.t + 1500];
    const statuses = new Set<string>();
    for (const t of at) {
      await seekTo(page, t);
      await framesLater(page, 3);
      const r = await read();
      console.log(`at ${t} ms: LEDs by status ${JSON.stringify(r.seen)}, ${r.humans} people with none`);
      expect(r.bad, `at ${t} ms`).toEqual([]);
      expect(r.floating, "no hologram emblem or stem over a head").toEqual([]);
      expect(r.humans).toBeGreaterThan(0);
      for (const k of Object.keys(r.seen)) statuses.add(k);
    }
    expect([...statuses], "a processing and a waiting worker were on screen").toEqual(expect.arrayContaining(["processing", "approval"]));
    expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
  });

  /**
   * For the orchestrator's blind review: one digital worker per LED status, close up, mid and far, front and back,
   * at 1440×900, into tmp/le-led/ (gitignored). The moment comes from the missions themselves (the first time a
   * worker on screen is in that state); the camera is placed with the app's own controls.
   */
  test("captures every LED status close, mid and far, front and back", async ({ page }) => {
    const errors = collectErrors(page);
    await enter(page);
    page.on("framenavigated", (f) => { if (f === page.mainFrame()) errors.push(`navigated: ${f.url()}`); });
    const out = resolve(process.cwd(), "../../tmp/le-led");
    mkdirSync(out, { recursive: true });
    const found = await page.evaluate(async () => {
      const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
      const labels = await load("/src/ui/labels.ts");
      const levels = await load("/src/engine/levels.ts");
      const encounters = await load("/src/scene/encounters.ts");
      const hexOf = labels.LED_STATE_HEX as Record<string, { status: string }>;
      const floorOf = levels.floorOf as (y: number) => number;
      const poseNow = encounters.poseNow as (s: unknown, id: string) => { activity: string } | null;
      const store = window.__livingEnterpriseStore!;
      const out: Record<string, { mission: string; t: number; id: string; floor: number }> = {};
      for (const m of store.getState().missions) {
        store.getState().startMission(m.id);
        store.getState().pause();
        for (let t = 0; t < m.durationMs && Object.keys(out).length < 5; t += 2000) {
          store.getState().seek(t);
          const s = store.getState();
          for (const w of s.workers) {
            const status = hexOf[s.snapshot.workerStates[w.id] ?? w.baseState].status;
            if (out[status] || (poseNow(s, w.id)?.activity ?? "desk") !== "desk") continue;
            out[status] = { mission: m.id, t, id: w.id, floor: floorOf(w.workstation.position[1] ?? 0) };
          }
        }
      }
      return out;
    });
    console.log(`LED captures: ${JSON.stringify(found)}`);
    const manifest: Record<string, unknown> = {};
    expect(Object.keys(found)).toEqual(expect.arrayContaining(["online", "processing", "approval", "resting"]));
    // Distance and height of the camera, per shot and side: from behind, closer and higher, over the chair back and clear of the desk behind.
    const shots: [string, Record<"front" | "back", [number, number]>][] = [
      ["close", { front: [1.7, 1.45], back: [1.15, 1.85] }], ["mid", { front: [4.5, 2.4], back: [3.2, 2.9] }], ["far", { front: [13, 6], back: [11, 7.5] }],
    ];
    // The office as the owner approved it, for side-by-side review: the default view and the tower from above, the hero mission running.
    const hero = await heroTimes(page);
    await page.evaluate(({ id, t }) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.seek(t); s.setCameraPreset("executive-overview"); }, { id: hero.id, t: hero.handoff.t + 1500 });
    await settled(page);
    await framesLater(page, 4);
    await page.screenshot({ path: `${out}/overview-default.png` });
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("isometric"));
    await settled(page);
    await framesLater(page, 4);
    await page.screenshot({ path: `${out}/overview-isometric.png` });
    for (const [status, f] of Object.entries(found)) {
      await page.evaluate(({ mission, t, floor }) => {
        const s = window.__livingEnterpriseStore!.getState();
        s.startMission(mission); s.pause(); s.seek(t); s.setAutoPilot(false);
        s.setCameraPreset(`floor-${floor}` as never);
      }, f);
      await settled(page);
      // What is on screen is what the file says: the worker is in that status at that moment.
      const now = await page.evaluate(async (id) => {
        const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
        const labels = await load("/src/ui/labels.ts") as { LED_STATE_HEX: Record<string, { status: string }> };
        const s = window.__livingEnterpriseStore!.getState();
        const state = s.snapshot.workerStates[id] ?? s.workers.find((w) => w.id === id)!.baseState;
        return { state, status: labels.LED_STATE_HEX[state].status, tMs: s.tMs, mission: s.missionId };
      }, f.id);
      expect(now.status, `${status}: ${f.id} at ${now.tMs} ms is ${now.state}`).toBe(status);
      manifest[status] = { ...f, ...now };
      for (const [shot, at] of shots) for (const side of ["front", "back"] as const) {
        const [d, h] = at[side];
        await page.evaluate(({ id, d, h, side }) => {
          const s = window.__livingEnterpriseStore!.getState();
          const w = s.workers.find((x) => x.id === id)!;
          const [x, y, z] = w.workstation.position;
          const r = w.workstation.rotationY;
          // In front of the desk the monitor is in the way: three-quarters from the front, or from a little off straight behind.
          const a = r + (side === "front" ? 0.62 : Math.PI + 0.3);
          type Root = { getState(): { controls: { setLookAt(...v: [number, number, number, number, number, number, boolean]): Promise<void> } } };
          const holder = window.__livingEnterpriseScene!.children.find((c) => (c as unknown as { __r3f?: { root?: Root } }).__r3f?.root) as unknown as { __r3f: { root: Root } };
          const ty = (y ?? 0) + 1.05;
          void holder.__r3f.root.getState().controls.setLookAt(x + Math.sin(a) * d, (y ?? 0) + h, z + Math.cos(a) * d, x + Math.sin(r) * 0.25, ty, z + Math.cos(r) * 0.25, false);
        }, { id: f.id, d, h, side });
        await settled(page);
        await framesLater(page, 4);
        await page.screenshot({ path: `${out}/${status}-${shot}-${side}.png` });
      }
    }
    writeFileSync(`${out}/manifest.json`, JSON.stringify(manifest, null, 2));
    expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
  });
});

/**
 * rings slice (owner 2026-11-08: "khi DW làm việc có 1 thanh process nhỏ trên đầu để biết DW đó đang xử lý"): a small
 * progress bar over a digital worker while it processes, read from the drawn scene (`progress-bar` instances, and the
 * DEV readout `barsOnScreen` of progressBar/ProgressBars.tsx), the rules from the dev server's own modules. Captures of
 * the default, follow and walk cameras at 1440×900 go to tmp/le-fix/rings/ for the orchestrator's blind review.
 */
test.describe("rings slice: a progress bar over a digital worker at work, a soft pool for the person in focus", () => {
  test.setTimeout(420_000);
  const OUT_RINGS = resolve(process.cwd(), "../../tmp/le-fix/rings");

  /** Everything the bar checks need from one frame: the bars, their owners' states, the name tags, the draw calls. */
  const frameOf = (page: Page) => page.evaluate(async () => {
    const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
    const store = await load("/src/engine/store.ts");
    const fv = await load("/src/scene/building/floorView.ts");
    const pb = await load("/src/scene/progressBar/progressBar.ts");
    const onScreen = window.__livingEnterpriseScene!.getObjectByName("progress-bars")?.userData.onScreen as { bars: { id: string; level: number; wanted: boolean; fill: number | null; l: number; t: number; r: number; b: number; hDevicePx: number; headTop: number }[] } | undefined;
    const stateOf = store.selectWorkerState as (s: unknown, id: string) => string;
    const view = (fv.currentFloorView as () => { show: Record<number, string> })();
    const s = window.__livingEnterpriseStore!.getState();
    const digital = new Set(s.workers.map((w) => w.id));
    const bars = (onScreen?.bars ?? []).map((b) => ({ ...b, digital: digital.has(b.id), state: stateOf(s, b.id) }));
    const origin = window.__livingEnterpriseGL!.domElement.getBoundingClientRect();
    const tags = [...document.querySelectorAll<HTMLElement>('[data-testid^="nameplate-"]')]
      .filter((el) => el.dataset.testid !== "nameplate-layer" && el.style.visibility === "visible")
      .map((el) => { const r = el.getBoundingClientRect(); return { id: el.dataset.testid!.slice("nameplate-".length), l: r.left - origin.left, t: r.top - origin.top, r: r.right - origin.left, b: r.bottom - origin.top }; });
    let meshes = 0;
    window.__livingEnterpriseScene!.traverse((o) => { if (o.name === "progress-bar" && o.visible && o.parent?.visible !== false) meshes++; });
    return { bars, tags, meshes, fullFloors: [0, 1, 2].filter((f) => view.show[f] === "full").length, maxBars: pb.MAX_BARS as number, dpr: window.devicePixelRatio };
  });

  type Frame = Awaited<ReturnType<typeof frameOf>>;
  const overlaps = (a: { l: number; t: number; r: number; b: number }, b: { l: number; t: number; r: number; b: number }) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;

  /** The rules every view must keep; returns what it measured, for the log. */
  function expectBars(f: Frame, what: string): string {
    const lit = f.bars.filter((b) => b.level > 0.5);
    const wanted = f.bars.filter((b) => b.wanted);
    expect(lit.length, `${what}: bars are drawn`).toBeGreaterThan(0);
    expect(wanted.length, `${what}: at most MAX_BARS`).toBeLessThanOrEqual(f.maxBars);
    expect(f.meshes, `${what}: one draw per floor in full view`).toBeLessThanOrEqual(f.fullFloors);
    for (const b of wanted) {
      expect(b.digital, `${what}: ${b.id} has a bar and is not a digital worker`).toBe(true);
      expect(["WORKING", "COLLABORATING"], `${what}: ${b.id} has a bar while ${b.state}`).toContain(b.state);
    }
    const own: string[] = [];
    const otherTags: string[] = [];
    for (const b of lit) {
      expect(b.hDevicePx, `${what}: ${b.id}'s bar is ${b.hDevicePx.toFixed(1)} device px tall`).toBeGreaterThanOrEqual(3);
      expect(b.b, `${what}: ${b.id}'s bar sits on its head`).toBeLessThanOrEqual(b.headTop + 0.5);
      for (const t of f.tags) if (overlaps(b, t)) (t.id === b.id ? own : otherTags).push(`${b.id}×${t.id}`);
    }
    expect(own, `${what}: a bar under its own name tag`).toEqual([]);
    expect(otherTags, `${what}: a bar under someone else's name tag`).toEqual([]);
    const stacked: string[] = [];
    for (let i = 0; i < wanted.length; i++) for (let j = i + 1; j < wanted.length; j++) if (overlaps(wanted[i], wanted[j])) stacked.push(`${wanted[i].id}×${wanted[j].id}`);
    expect(stacked, `${what}: two bars on top of each other`).toEqual([]);
    return `${what}: ${lit.length} bar(s) lit, ${wanted.length} picked, ${f.meshes} draw(s) on ${f.fullFloors} floor(s), height ${Math.min(...lit.map((b) => b.hDevicePx)).toFixed(1)}–${Math.max(...lit.map((b) => b.hDevicePx)).toFixed(1)} device px, ${f.tags.length} tag(s) up`;
  }

  /** Let every fade settle (LIGHT_TAU_S 0.6 s: 98 % in 2.4 s) and a few frames be drawn. */
  const calm = async (page: Page) => { await settled(page); await page.waitForTimeout(2600); await framesLater(page, 3); };

  test("bars only over digital workers at work, a few at once, never a sub-pixel line, clear of heads and name tags: default, follow and walk", async ({ page }) => {
    const errors = collectErrors(page);
    await enter(page);
    mkdirSync(OUT_RINGS, { recursive: true });
    const hero = await heroTimes(page);
    const log: string[] = [];
    // Where each bar is drawn in each capture (stage px), for the reviewer.
    const drawn: Record<string, { id: string; l: number; t: number; r: number; b: number; fill: number | null }[]> = {};
    const view = async (name: string) => {
      const f = await frameOf(page);
      log.push(expectBars(f, name));
      drawn[name] = f.bars.filter((b) => b.level > 0.5).map(({ id, l, t, r, b, fill }) => ({ id, l: Math.round(l), t: Math.round(t), r: Math.round(r), b: Math.round(b), fill }));
    };
    await page.evaluate(({ id, t }) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.seek(t); s.setCameraPreset("executive-overview"); }, { id: hero.id, t: hero.handoff.t + 1500 });
    await calm(page);
    await view("default");
    expect((await floorMarks(page)).rings).toEqual([]);
    await page.screenshot({ path: `${OUT_RINGS}/default.png` });

    // Follow: the camera settles on the receiver of the handoff, who stands in the follow pool.
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("follow-workflow"));
    await seekTo(page, hero.handoff.t + 9000);
    await expect.poll(() => scene(page).then((d) => d.subject), { timeout: 30_000 }).toBe(hero.handoff.to);
    await calm(page);
    await view("follow");
    const marks = await floorMarks(page);
    expect(marks.pools, "the followed person's pool").toContain(hero.handoff.to);
    expect(marks.rings).toEqual([]);
    await page.screenshot({ path: `${OUT_RINGS}/follow.png` });

    // Walk: on the default camera's floor, up to a digital worker at work.
    const { defaultFloor } = await appConstants(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("executive-overview"));
    await page.evaluate((f) => window.__le_walkStore!.getState().enter(f as 0 | 1 | 2), defaultFloor);
    await expect.poll(() => page.evaluate(() => window.__le_walk?.phase), { timeout: 90_000 }).toBe("walking");
    const target = await page.evaluate(async (f) => {
      const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
      const store = await load("/src/engine/store.ts");
      const levels = await load("/src/engine/levels.ts");
      const stateOf = store.selectWorkerState as (s: unknown, id: string) => string;
      const floorOf = levels.floorOf as (y: number) => number;
      const s = window.__livingEnterpriseStore!.getState();
      const w = window.__le_walk!;
      const busy = s.workers.filter((x) => floorOf(x.workstation.position[1] ?? 0) === f && ["WORKING", "COLLABORATING"].includes(stateOf(s, x.id)));
      busy.sort((a, b) => Math.hypot(a.workstation.position[0] - w.x, a.workstation.position[2] - w.z) - Math.hypot(b.workstation.position[0] - w.x, b.workstation.position[2] - w.z));
      return busy[0]?.id ?? null;
    }, defaultFloor);
    expect(target, "a digital worker at work on the floor to walk to").not.toBeNull();
    await page.evaluate((id) => window.__le_walkStore!.getState().walkTo(id), target!);
    await expect.poll(() => page.evaluate(() => window.__le_walk?.arrivedAt ?? null), { timeout: 120_000, intervals: [500] }).toBe(target);
    await page.waitForTimeout(2600);
    // The orbit rig's frame count stands still in walk mode: wait on the renderer's own.
    const rendered = await page.evaluate(() => window.__le_scene!.render?.frame ?? 0);
    await expect.poll(() => page.evaluate(() => window.__le_scene!.render?.frame ?? 0), { timeout: 30_000 }).toBeGreaterThanOrEqual(rendered + 3);
    await view("walk");
    await page.screenshot({ path: `${OUT_RINGS}/walk.png` });
    await page.evaluate(() => window.__le_walkStore!.getState().exit());
    await expect.poll(() => page.evaluate(() => window.__le_walk?.phase), { timeout: 90_000 }).toBe("idle");
    writeFileSync(`${OUT_RINGS}/manifest.json`, JSON.stringify({ mission: hero.id, default: hero.handoff.t + 1500, follow: hero.handoff.t + 9000, walkTo: target, log, drawn }, null, 2));
    console.log(log.join("\n"));
    expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
  });

  test("a bar's fill is its worker's own step on the mission clock: it holds while paused and follows a scrub forward and back", async ({ page }) => {
    const errors = collectErrors(page);
    await enter(page);
    const hero = await heroTimes(page);
    // A digital worker's own step from the hero mission's script: the longest one, read from its events.
    const step = await page.evaluate((id) => {
      const s = window.__livingEnterpriseStore!.getState();
      const m = s.missions.find((x) => x.id === id)!;
      const digital = new Set(s.workers.map((w) => w.id));
      const spans = m.steps.map((st) => {
        const a = m.events.find((e) => e.type === "step.started" && e.stepId === st.id)?.t;
        const b = m.events.find((e) => (e.type === "step.completed" || e.type === "step.failed") && e.stepId === st.id)?.t;
        return { worker: st.workerId, a, b, approval: m.events.some((e) => e.type === "approval.requested" && e.stepId === st.id) };
      }).filter((x): x is { worker: string; a: number; b: number; approval: boolean } => digital.has(x.worker) && x.a !== undefined && x.b !== undefined && !x.approval);
      spans.sort((p, q) => (q.b - q.a) - (p.b - p.a));
      return spans[0];
    }, hero.id);
    expect(step, "the hero mission has a digital worker's step").toBeDefined();
    await page.evaluate(({ id, worker }) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.focusWorker(worker); }, { id: hero.id, worker: step.worker });
    const fillAt = async (k: number) => {
      await seekTo(page, step.a + (step.b - step.a) * k);
      await calm(page);
      const f = await frameOf(page);
      const bar = f.bars.find((b) => b.id === step.worker && b.wanted);
      expect(bar, `${step.worker}'s bar at ${k}`).toBeDefined();
      return bar!.fill;
    };
    const first = await fillAt(0.3);
    expect(first).toBeCloseTo(0.3, 2);
    await page.waitForTimeout(1000);
    expect((await frameOf(page)).bars.find((b) => b.id === step.worker)!.fill, "paused: it holds").toBe(first);
    expect(await fillAt(0.75)).toBeCloseTo(0.75, 2);
    expect(await fillAt(0.3), "scrubbed back").toBeCloseTo(0.3, 2);
    mkdirSync(OUT_RINGS, { recursive: true });
    await page.screenshot({ path: `${OUT_RINGS}/selected-closeup.png` });
    expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
  });
});
