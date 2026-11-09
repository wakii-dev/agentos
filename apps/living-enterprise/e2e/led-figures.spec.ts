/**
 * Digital workers' status LEDs read from the default camera (slice led-2, owner design sheet 2026-11-08: "chỉ cần nhìn
 * LED và thẻ DW là nhận biết được trạng thái"), and the review captures of the figure.
 *
 * Coverage is measured, not judged: at the default camera at 1440×900, the same still frame is taken twice, once as
 * drawn and once with every digital worker's LED colour set to black, and the pixels that differ inside each
 * figure's box on screen are that figure's LEDs. Mission paused and reduced motion on, so nothing else moves between
 * the two (the pulse and the running light hold still at their own level, figureShaderLed.ts).
 *
 * Captures go to tmp/le-fix2/figures/led/ (gitignored): every LED status close, mid and far, front and back, the front taken
 * three-quarters from the side of the desk with nothing between the camera and the figure (a ray test against the
 * scene picks the angle), plus the default and isometric overviews and a manifest.
 */
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import type * as THREE from "three";
import type { SceneDebug } from "../src/scene/sceneDebug";
import { collectErrors, dismissReveal } from "./helpers/shell";

const OUT = resolve(process.cwd(), "../../tmp/le-fix2/figures/led");
/** A pixel is an LED's when it changes by at least this much (0..255, its largest channel) with the LED off. */
const DIFF_MIN = 14;
/**
 * The best-lit figure of each status at the default camera covers at least this many pixels of its colour at 1440×900
 * (CSS px, DPR 1): a patch about 5 × 5 px, readable at a glance rather than a single pixel lost in the antialiasing.
 */
const MIN_STATUS_PX = 25;
/** And the figures of a status on screen cover at least this many on the median: not one lucky figure alone. */
const MIN_MEDIAN_PX = 10;

const sceneOf = (page: Page) => page.evaluate(() => JSON.parse(JSON.stringify(window.__le_scene)) as SceneDebug);

async function framesLater(page: Page, n = 2): Promise<void> {
  const start = (await sceneOf(page)).frame;
  await expect.poll(() => sceneOf(page).then((d) => d.frame), { timeout: 30_000, intervals: [100] }).toBeGreaterThanOrEqual(start + n);
}

async function settled(page: Page): Promise<void> {
  const cam = () => page.evaluate(() => ({ frame: window.__le_scene!.frame, p: window.__livingEnterpriseCamera!.position.toArray() }));
  await expect.poll(async () => {
    const a = await cam();
    await expect.poll(() => sceneOf(page).then((d) => d.frame), { timeout: 20_000, intervals: [100] }).toBeGreaterThanOrEqual(a.frame + 3);
    const b = await cam();
    return Math.hypot(a.p[0] - b.p[0], a.p[1] - b.p[1], a.p[2] - b.p[2]);
  }, { timeout: 40_000, intervals: [200] }).toBeLessThan(0.02);
}

async function enter(page: Page): Promise<void> {
  await page.goto("/office");
  await page.waitForFunction(() => !!window.__livingEnterpriseStore && !!document.querySelector('[data-testid="stage"]'), null, { timeout: 60_000 });
  await expect.poll(() => page.evaluate(() => {
    const s = window.__livingEnterpriseStore!.getState();
    if (s.intro !== "done") s.setIntro("done");
    s.setAutoPilot(false);
    return window.__livingEnterpriseStore!.getState().intro;
  }), { timeout: 30_000 }).toBe("done");
  await expect(page.getByTestId("intro-title-card")).toBeHidden({ timeout: 60_000 });
  await page.waitForFunction(() => !!window.__le_scene?.ready, null, { timeout: 60_000 });
}

/** Turn every digital worker's LEDs off (black) or back to what they were. The rig sets them again only on a change of state. */
async function ledsOn(page: Page, on: boolean): Promise<void> {
  await page.evaluate((lit) => {
    type Led = { uLedColor: { value: THREE.Color } };
    const w = window as unknown as { __led2Saved?: Map<Led, number[]> };
    const saved = (w.__led2Saved ??= new Map());
    window.__livingEnterpriseScene!.traverse((o) => {
      const led = ((o as THREE.Mesh).material as THREE.Material | undefined)?.userData?.figure?.led as Led | null | undefined;
      if (!led) return;
      if (!lit) { if (!saved.has(led)) saved.set(led, led.uLedColor.value.toArray()); led.uLedColor.value.setRGB(0, 0, 0); }
      else { const c = saved.get(led); if (c) led.uLedColor.value.fromArray(c); }
    });
    if (lit) saved.clear();
  }, on);
}

interface Box { id: string; status: string; x0: number; y0: number; x1: number; y1: number }

/** Every digital worker drawn now, its status and its box on screen (CSS px), from its seat and its height. */
async function dwBoxes(page: Page): Promise<Box[]> {
  return page.evaluate(async () => {
      const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
    const labels = await load("/src/ui/labels.ts") as unknown as { LED_STATE_HEX: Record<string, { status: string }> };
    const s = window.__livingEnterpriseStore!.getState();
    const sc = window.__livingEnterpriseScene!;
    const camera = window.__livingEnterpriseCamera! as THREE.PerspectiveCamera;
    camera.updateMatrixWorld();
    const right = camera.position.clone().set(1, 0, 0).applyQuaternion(camera.quaternion);
    const out: Box[] = [];
    for (const w of s.workers) {
      const g = sc.getObjectByName(`worker-${w.id}`);
      if (!g) continue;
      let shown = true;
      for (let o: THREE.Object3D | null = g; o; o = o.parent) if (!o.visible) shown = false;
      let rigged = false;
      g.traverse((o) => { if ((o as THREE.SkinnedMesh).isSkinnedMesh && o.visible && ((o as THREE.Mesh).material as THREE.Material).userData.figure?.led) rigged = true; });
      if (!shown || !rigged) continue;
      const at = g.getWorldPosition(camera.position.clone());
      const xs: number[] = [];
      const ys: number[] = [];
      for (const dy of [0, 0.75, 1.5]) for (const side of [-0.4, 0.4]) {
        const v = at.clone().addScaledVector(right, side);
        v.y += dy;
        v.project(camera);
        if (v.z > 1) continue;
        xs.push((v.x * 0.5 + 0.5) * innerWidth);
        ys.push((0.5 - v.y * 0.5) * innerHeight);
      }
      if (xs.length < 6) continue;
      const box = { x0: Math.max(0, Math.min(...xs)), x1: Math.min(innerWidth, Math.max(...xs)), y0: Math.max(0, Math.min(...ys)), y1: Math.min(innerHeight, Math.max(...ys)) };
      if (box.x1 - box.x0 < 2 || box.y1 - box.y0 < 2) continue;
      const state = s.snapshot.workerStates[w.id] ?? w.baseState;
      out.push({ id: w.id, status: labels.LED_STATE_HEX[state].status, ...box });
    }
    return out;
  });
}

/**
 * Pixels per box that are the LEDs': the same still frame taken lit, unlit and lit again; a pixel counts when the two
 * lit frames agree (nothing else moved there), the unlit one differs by DIFF_MIN or more, and the difference is in the
 * LED's own colour (its hue, not a change of brightness that happens to land there).
 */
async function ledPixels(page: Page, boxes: Box[]): Promise<Record<string, number>> {
  const lit = (await page.screenshot()).toString("base64");
  await ledsOn(page, false);
  await framesLater(page, 3);
  const off = (await page.screenshot()).toString("base64");
  await ledsOn(page, true);
  await framesLater(page, 3);
  const again = (await page.screenshot()).toString("base64");
  return page.evaluate(async ({ shots, boxes, min }) => {
    const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
    const labels = await load("/src/ui/labels.ts") as unknown as { LED_HEX: Record<string, string> };
    const decode = async (b64: string) => {
      const img = new Image();
      img.src = `data:image/png;base64,${b64}`;
      await img.decode();
      const c = document.createElement("canvas");
      c.width = img.width;
      c.height = img.height;
      const ctx = c.getContext("2d")!;
      ctx.drawImage(img, 0, 0);
      return { d: ctx.getImageData(0, 0, c.width, c.height).data, w: c.width, scale: c.width / innerWidth };
    };
    const [A, B, C] = [await decode(shots[0]), await decode(shots[1]), await decode(shots[2])];
    const out: Record<string, number> = {};
    const dbg: Record<string, number[]> = {};
    for (const bx of boxes) {
      const hex = labels.LED_HEX[bx.status];
      const led = [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];
      const ll = Math.hypot(led[0], led[1], led[2]);
      let n = 0;
      let nb = 0;
      let ns = 0;
      for (let y = Math.floor(bx.y0 * A.scale); y < Math.ceil(bx.y1 * A.scale); y++) {
        for (let x = Math.floor(bx.x0 * A.scale); x < Math.ceil(bx.x1 * A.scale); x++) {
          const i = (y * A.w + x) * 4;
          const steady = Math.max(Math.abs(A.d[i] - C.d[i]), Math.abs(A.d[i + 1] - C.d[i + 1]), Math.abs(A.d[i + 2] - C.d[i + 2])) < 8;
          const d = [A.d[i] - B.d[i], A.d[i + 1] - B.d[i + 1], A.d[i + 2] - B.d[i + 2]];
          const big = Math.max(Math.abs(d[0]), Math.abs(d[1]), Math.abs(d[2])) >= min;
          const hue = (d[0] * led[0] + d[1] * led[1] + d[2] * led[2]) / (Math.hypot(d[0], d[1], d[2]) * ll + 1e-6);
          if (big) nb++;
          if (big && steady) ns++;
          if (steady && big && hue >= 0.75) n++;
        }
      }
      out[bx.id] = n / (A.scale * A.scale);
      dbg[bx.id] = [nb, ns, n];
    }
    console.log(`led2 px ${JSON.stringify(dbg)}`);
    return out;
  }, { shots: [lit, off, again], boxes, min: DIFF_MIN });
}

/** The 3D stage alone, every DOM layer over it hidden (cards, bars, tooltips): what is measured or shown is the figure. */
async function stageOnly(page: Page, on: boolean): Promise<void> {
  await page.evaluate((hide) => {
    let tag = document.getElementById("led2-stage-only");
    if (!hide) { tag?.remove(); return; }
    tag ??= Object.assign(document.createElement("style"), { id: "led2-stage-only" });
    tag.textContent = "body * { visibility: hidden !important; } canvas { visibility: visible !important; }";
    document.head.appendChild(tag);
  }, on);
}

const median = (v: number[]) => { const s = [...v].sort((a, b) => a - b); return s.length ? s[Math.floor((s.length - 1) / 2)] : 0; };

test.describe("digital workers' status LEDs", () => {
  test.setTimeout(420_000);

  test("at the default camera at 1440×900, every status colour covers a measurable patch on a figure", async ({ page }) => {
    const errors = collectErrors(page);
    page.on("console", (m) => { if (m.text().startsWith("led2")) console.log(m.text()); });
    await enter(page);
    await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.setReducedMotion(true); s.startMission(s.missions[0].id); s.pause(); s.setCameraPreset("executive-overview"); });
    await settled(page);
    // For each status, the moment with the most digital workers of it on screen at the default camera.
    const moments = await page.evaluate(async () => {
      const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
      const labels = await load("/src/ui/labels.ts") as unknown as { LED_STATE_HEX: Record<string, { status: string }> };
      const store = window.__livingEnterpriseStore!;
      const camera = window.__livingEnterpriseCamera!;
      camera.updateMatrixWorld();
      const v = camera.position.clone();
      const onScreen = (p: readonly number[]) => { v.set(p[0], (p[1] ?? 0) + 1.2, p[2]).project(camera); return Math.abs(v.x) < 0.95 && Math.abs(v.y) < 0.95 && v.z < 1; };
      const best: Record<string, { mission: string; t: number; n: number }> = {};
      for (const m of store.getState().missions) {
        store.getState().startMission(m.id);
        store.getState().pause();
        for (let t = 0; t < m.durationMs; t += 3000) {
          store.getState().seek(t);
          const s = store.getState();
          const count: Record<string, number> = {};
          for (const w of s.workers) {
            if (!onScreen(w.workstation.position)) continue;
            const st = labels.LED_STATE_HEX[s.snapshot.workerStates[w.id] ?? w.baseState].status;
            count[st] = (count[st] ?? 0) + 1;
          }
          for (const [st, n] of Object.entries(count)) if (n > (best[st]?.n ?? 0)) best[st] = { mission: m.id, t, n };
        }
      }
      return best;
    });
    console.log(`moments: ${JSON.stringify(moments)}`);
    expect(Object.keys(moments), "every status the data has, on screen at the default camera").toEqual(expect.arrayContaining(["online", "processing", "approval", "error", "resting"]));
    const report: Record<string, { max: number; median: number; figures: number; px: Record<string, number> }> = {};
    for (const [status, m] of Object.entries(moments)) {
      await page.evaluate(({ mission, t }) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(mission); s.pause(); s.seek(t); s.setAutoPilot(false); s.setCameraPreset("executive-overview"); }, m);
      // A finished mission's result card covers the stage: closed, as a viewer would.
      await page.waitForTimeout(500);
      if (await page.getByTestId("value-reveal").isVisible()) await dismissReveal(page);
      await settled(page);
      await framesLater(page, 4);
      await stageOnly(page, true);
      await framesLater(page, 2);
      const boxes = (await dwBoxes(page)).filter((b) => b.status === status);
      const px = await ledPixels(page, boxes);
      const counts = Object.values(px);
      report[status] = { max: Math.max(0, ...counts), median: median(counts), figures: counts.length, px };
      await page.screenshot({ path: `${OUT}/coverage-${status}.png` });
      await stageOnly(page, false);
    }
    mkdirSync(OUT, { recursive: true });
    writeFileSync(`${OUT}/coverage.json`, JSON.stringify(report, null, 2));
    console.log(`LED px at the default camera: ${JSON.stringify(Object.fromEntries(Object.entries(report).map(([k, r]) => [k, { max: r.max, median: r.median, figures: r.figures }])))}`);
    for (const [status, r] of Object.entries(report)) {
      expect(r.figures, `${status}: no digital worker of it drawn on screen`).toBeGreaterThan(0);
      expect(r.max, `${status}: its best-lit figure`).toBeGreaterThanOrEqual(MIN_STATUS_PX);
      expect(r.median, `${status}: the median figure`).toBeGreaterThanOrEqual(MIN_MEDIAN_PX);
    }
    expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
  });

  test("captures every LED status close, mid and far, front and back, from the open side", async ({ page }) => {
    const errors = collectErrors(page);
    await enter(page);
    mkdirSync(OUT, { recursive: true });
    const found = await page.evaluate(async () => {
      const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
      const labels = await load("/src/ui/labels.ts") as unknown as { LED_STATE_HEX: Record<string, { status: string }> };
      const levels = await load("/src/engine/levels.ts") as unknown as { floorOf: (y: number) => number };
      const encounters = await load("/src/scene/encounters.ts") as unknown as { poseNow: (s: unknown, id: string) => { activity: string } | null };
      const store = window.__livingEnterpriseStore!;
      const out: Record<string, { mission: string; t: number; id: string; floor: number }> = {};
      for (const m of store.getState().missions) {
        store.getState().startMission(m.id);
        store.getState().pause();
        for (let t = 0; t < m.durationMs && Object.keys(out).length < 5; t += 2000) {
          store.getState().seek(t);
          const s = store.getState();
          for (const w of s.workers) {
            const status = labels.LED_STATE_HEX[s.snapshot.workerStates[w.id] ?? w.baseState].status;
            if (out[status] || (encounters.poseNow(s, w.id)?.activity ?? "desk") !== "desk") continue;
            out[status] = { mission: m.id, t, id: w.id, floor: levels.floorOf(w.workstation.position[1] ?? 0) };
          }
        }
      }
      return out;
    });
    console.log(`LED captures: ${JSON.stringify(found)}`);
    expect(Object.keys(found)).toEqual(expect.arrayContaining(["online", "processing", "approval", "error", "resting"]));
    await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(s.missions[0].id); s.pause(); s.seek(s.missions[0].durationMs * 0.3); s.setCameraPreset("executive-overview"); });
    await settled(page);
    await framesLater(page, 4);
    await page.screenshot({ path: `${OUT}/overview-default.png` });
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("isometric"));
    await settled(page);
    await framesLater(page, 4);
    await page.screenshot({ path: `${OUT}/overview-isometric.png` });
    const manifest: Record<string, unknown> = {};
    // Distance and height per shot; the angle round the figure is chosen in the page, clear of anything in the way.
    const shots: [string, number, number][] = [["close", 1.75, 1.5], ["mid", 4.5, 2.5], ["far", 12, 5.5]];
    for (const [status, f] of Object.entries(found)) {
      await page.evaluate(({ mission, t, floor }) => {
        const s = window.__livingEnterpriseStore!.getState();
        s.startMission(mission); s.pause(); s.seek(t); s.setAutoPilot(false);
        s.setCameraPreset(`floor-${floor}` as never);
      }, f);
      await settled(page);
      const now = await page.evaluate(async (id) => {
        const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
        const labels = await load("/src/ui/labels.ts") as unknown as { LED_STATE_HEX: Record<string, { status: string }> };
        const s = window.__livingEnterpriseStore!.getState();
        const state = s.snapshot.workerStates[id] ?? s.workers.find((w) => w.id === id)!.baseState;
        return { state, status: labels.LED_STATE_HEX[state].status, tMs: s.tMs, mission: s.missionId };
      }, f.id);
      expect(now.status, `${status}: ${f.id} at ${now.tMs} ms is ${now.state}`).toBe(status);
      // The figure alone: the cards and bars over the stage are hidden for these shots (the overviews keep them).
      await stageOnly(page, true);
      const angles: Record<string, number> = {};
      for (const [shot, d, h] of shots) for (const side of ["front", "back"] as const) {
        const a = await page.evaluate(async ({ id, d, h, side }) => {
          const load = (path: string) => import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
          const T = await load("/node_modules/three/build/three.module.js") as unknown as typeof THREE;
          const s = window.__livingEnterpriseStore!.getState();
          const w = s.workers.find((x) => x.id === id)!;
          const [x, y0, z] = w.workstation.position;
          const y = y0 ?? 0;
          const r = w.workstation.rotationY;
          const sc = window.__livingEnterpriseScene!;
          const own = sc.getObjectByName(`worker-${id}`);
          const shown = (o: THREE.Object3D) => { for (let p: THREE.Object3D | null = o; p; p = p.parent) { if (!p.visible || p === own) return false; } return true; };
          // Front: three-quarters to a side, past the monitor's edge. Back: a little off straight behind, over the chair.
          const tries = side === "front" ? [0.8, -0.8, 1.0, -1.0, 1.2, -1.2, 1.4, -1.4] : [Math.PI + 0.35, Math.PI - 0.35, Math.PI + 0.6, Math.PI - 0.6];
          const targets = [[0, 1.5, 0.05], [0, 1.25, 0.12], [0.18, 1.35, 0], [-0.18, 1.35, 0], [0, 1.05, 0.15]];
          const ray = new T.Raycaster();
          ray.camera = window.__livingEnterpriseCamera as never;
          let best = { a: r + tries[0], blocked: Infinity, clutter: Infinity };
          // Near clutter: what fills the frame between the camera and the figure (a monitor at the frame's edge), by rays
          // through a grid over the frame that hit something nearer than 60 % of the way.
          const view = window.__livingEnterpriseCamera as THREE.PerspectiveCamera;
          const probe = new T.PerspectiveCamera(view.fov, view.aspect, 0.05, 100);
          const look = new T.Vector3(x + Math.sin(r) * 0.1, y + 1.12, z + Math.cos(r) * 0.1);
          for (const t of tries) {
            const a = r + t;
            const eye = new T.Vector3(x + Math.sin(a) * d, y + h, z + Math.cos(a) * d);
            let blocked = 0;
            for (const [lx, ly, lz] of targets) {
              const p = new T.Vector3(x + lx * Math.cos(r) + lz * Math.sin(r), y + ly, z - lx * Math.sin(r) + lz * Math.cos(r));
              const dir = p.clone().sub(eye);
              const len = dir.length();
              ray.set(eye, dir.normalize());
              ray.far = len - 0.35;
              const hit = ray.intersectObject(sc as never, true).find((i) => shown(i.object as never));
              if (hit) blocked++;
            }
            probe.position.copy(eye);
            probe.lookAt(look);
            probe.updateMatrixWorld();
            let clutter = 0;
            for (const nx of [-0.85, -0.45, 0, 0.45, 0.85]) for (const ny of [-0.8, -0.3, 0.3, 0.8]) {
              ray.setFromCamera(new T.Vector2(nx, ny), probe);
              ray.far = eye.distanceTo(look) * 0.6;
              if (ray.intersectObject(sc as never, true).some((i) => shown(i.object as never))) clutter++;
            }
            if (blocked * 100 + clutter < best.blocked * 100 + best.clutter) best = { a, blocked, clutter };
            if (blocked === 0 && clutter === 0) break;
          }
          type Root = { getState(): { controls: { setLookAt(...v: [number, number, number, number, number, number, boolean]): Promise<void> } } };
          const holder = sc.children.find((c) => (c as unknown as { __r3f?: { root?: Root } }).__r3f?.root) as unknown as { __r3f: { root: Root } };
          void holder.__r3f.root.getState().controls.setLookAt(x + Math.sin(best.a) * d, y + h, z + Math.cos(best.a) * d, x + Math.sin(r) * 0.1, y + 1.12, z + Math.cos(r) * 0.1, false);
          return { a: best.a - r, blocked: best.blocked, clutter: best.clutter };
        }, { id: f.id, d, h, side });
        angles[`${shot}-${side}`] = Number(a.a.toFixed(2));
        if (a.blocked > 0 || a.clutter > 4) console.log(`${status} ${shot} ${side}: ${a.blocked} of 5 sight lines blocked, ${a.clutter} of 20 frame rays on near clutter, at the best angle`);
        await settled(page);
        await framesLater(page, 4);
        await page.screenshot({ path: `${OUT}/${status}-${shot}-${side}.png` });
      }
      manifest[status] = { ...f, ...now, angles, ui: "hidden" };
      await stageOnly(page, false);
    }
    writeFileSync(`${OUT}/manifest.json`, JSON.stringify(manifest, null, 2));
    expect(errors.filter((e) => !/WebGL|GPU|swiftshader/i.test(e))).toEqual([]);
  });
});
