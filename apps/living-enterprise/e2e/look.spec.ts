/**
 * Look lane (Stage 6B): the brand signs and the post-FX tiers in a real browser (SwiftShader).
 * - Through the intro, held at fixed times with the DEV hook `window.__livingEnterpriseIntro.hold`:
 *   no page error; the facade carries the pharmacy's current Long Châu logo, loaded; the office
 *   band's outside-only parts (curtain-wall shell, fins, signs) hide once the camera is inside.
 * - The lobby brand wall's logo textures load (`window.__livingEnterpriseLogos`) and are on the wall.
 * - The post-FX tier follows the quality setting (`window.__livingEnterpriseFx`) without errors.
 */
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";

function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && !/favicon|404/.test(m.text())) errors.push(`console: ${m.text()}`); });
  return errors;
}

const logos = (page: Page) => page.evaluate(() => window.__livingEnterpriseLogos?.() ?? {});

/** Names of the logo files on meshes called `name` in the scene. */
const logoMeshes = (page: Page, name: string) => page.evaluate((n) => {
  const out: string[] = [];
  window.__livingEnterpriseScene?.traverse((o) => { if (o.name === n && typeof o.userData.logo === "string") out.push(o.userData.logo); });
  return out.sort();
}, name);

/** Whether the object named `name` and all its parents are visible (null when absent). */
const shown = (page: Page, name: string) => page.evaluate((n) => {
  let o = window.__livingEnterpriseScene?.getObjectByName(n) ?? null;
  if (!o) return null;
  for (; o; o = o.parent) if (!o.visible) return false;
  return true;
}, name);

async function boot(page: Page): Promise<void> {
  await page.goto("/office");
  await page.waitForFunction(() => !!window.__livingEnterpriseStore && !!window.__livingEnterpriseIntro && !!window.__livingEnterpriseScene, null, { timeout: 90_000 });
}

test.describe("look", () => {
  test("the intro shows the HQ with the current Long Châu logo, hides the outside once inside, and throws nothing", async ({ page }) => {
    test.setTimeout(240_000);
    const errors = collectErrors(page);
    await boot(page);
    // Inside the ground floor first (the UI ends the intro on a wall clock, and SwiftShader draws ~1 frame a second).
    await page.evaluate(() => { window.__livingEnterpriseIntro!.hold(12.4); const s = window.__livingEnterpriseStore!.getState(); s.setIntro("pending"); });
    await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().intro), { timeout: 30_000 }).toBe("playing");
    await expect.poll(() => shown(page, "intro-office-band"), { timeout: 30_000 }).toBe(false);
    // Back out on the approach: the band, its fins and the signs are there, with the current Long Châu logo loaded.
    await page.evaluate(() => window.__livingEnterpriseIntro!.hold(9.2));
    await expect.poll(() => shown(page, "intro-office-band"), { timeout: 30_000 }).toBe(true);
    // From the approach the ground floor wears the same warm curtain wall as the floors above.
    await expect.poll(() => shown(page, "ground-shell"), { timeout: 30_000 }).toBe(true);
    await expect.poll(async () => (await logos(page))["brand/longchau-pharmacy-official.png"], { timeout: 60_000 }).toBe("loaded");
    await expect.poll(() => logoMeshes(page, "facade-logo"), { timeout: 60_000 }).toEqual(["brand/fptshop-on-light.png", "brand/longchau-pharmacy-official.png"]);
    await expect.poll(() => logoMeshes(page, "crown-logo"), { timeout: 60_000 }).toEqual(["brand/fpt-retail-official.png"]);
    await page.evaluate(() => window.__livingEnterpriseIntro!.hold(null));
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("done"));
    await expect.poll(() => page.evaluate(() => window.__livingEnterpriseStore!.getState().intro)).toBe("done");
    await expect.poll(() => page.evaluate(() => !window.__livingEnterpriseScene!.getObjectByName("intro-exterior")), { timeout: 30_000 }).toBe(true);
    expect(errors).toEqual([]);
  });

  test("the brand wall's logos load and are on the wall", async ({ page }) => {
    test.setTimeout(180_000);
    const errors = collectErrors(page);
    await boot(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("done"));
    const wall = ["brand/fptshop-on-light.png", "brand/longchau-pharmacy-official.png", "brand/longchau-vaccine-official.png"];
    await expect.poll(async () => { const l = await logos(page); return wall.map((f) => l[f]); }, { timeout: 60_000 }).toEqual(["loaded", "loaded", "loaded"]);
    await expect.poll(() => logoMeshes(page, "brand-wall-logo"), { timeout: 60_000 }).toEqual(wall);
    expect(Object.entries(await logos(page)).filter(([, s]) => s === "failed")).toEqual([]);
    expect(errors).toEqual([]);
  });

  test("the sun's shadow frames the floor in view, and follows it", async ({ page }) => {
    test.setTimeout(180_000);
    const errors = collectErrors(page);
    await boot(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("done"));
    const sun = () => page.evaluate(() => window.__livingEnterpriseSun?.() ?? null);
    // The default view is a floor (PRESET_FLOOR); the shadow box is that storey, centred half a floor up.
    const FLOOR_H = 4.6;
    await expect.poll(async () => (await sun())?.focus ?? null, { timeout: 30_000 }).not.toBeNull();
    const first = (await sun())!;
    expect(first.targetY).toBeCloseTo(first.focus! * FLOOR_H + FLOOR_H / 2, 3);
    for (const [preset, floor] of [["floor-0", 0], ["floor-1", 1]] as const) {
      await page.evaluate((p) => window.__livingEnterpriseStore!.getState().setCameraPreset(p), preset);
      await expect.poll(async () => (await sun())?.focus, { timeout: 30_000 }).toBe(floor);
      expect((await sun())!.targetY).toBeCloseTo(floor * FLOOR_H + FLOOR_H / 2, 3);
    }
    // The tower in section: the whole tower.
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setCameraPreset("tower-section"));
    await expect.poll(async () => (await sun())?.focus, { timeout: 30_000 }).toBeNull();
    expect(errors).toEqual([]);
  });

  test("the post-FX tier follows the quality setting without errors", async ({ page }) => {
    test.setTimeout(180_000);
    const errors = collectErrors(page);
    await boot(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("done"));
    const fx = () => page.evaluate(() => window.__livingEnterpriseFx?.tier ?? null);
    for (const [q, tier] of [["high", "full"], ["balanced", "lite"], ["low", "off"], ["high", "full"]] as const) {
      await page.evaluate((x) => window.__livingEnterpriseStore!.getState().setQuality(x), q);
      await expect.poll(fx, { timeout: 30_000 }).toBe(tier);
      await page.waitForTimeout(800);
    }
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setQuality("auto"));
    expect(await page.evaluate(() => window.__livingEnterpriseFx?.tone)).toBe("neutral");
    // AO runs at half resolution on the full tier (n8ao's half-res target rebuilt for current three).
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setQuality("high"));
    await expect.poll(() => page.evaluate(() => window.__livingEnterpriseFx?.aoHalfRes ?? null), { timeout: 30_000 }).toBe(true);
    await page.waitForTimeout(1500);
    expect(errors).toEqual([]);
  });

  test("floor shadows are noise-free, the grade has its toe, and the skyline is stepped and veiled by distance", async ({ page }) => {
    test.setTimeout(180_000);
    const errors = collectErrors(page);
    await boot(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("done"));
    expect(await page.evaluate(() => window.__livingEnterpriseFx?.toe ?? 0)).toBeGreaterThan(0);
    // Every compiled program that samples a shadow map does so with the fixed, noise-free taps (Lighting.smoothShadowChunk).
    const shadowPrograms = () => page.evaluate(() => {
      const gl = window.__livingEnterpriseGL!;
      const ctx = gl.getContext();
      const out = { shadowed: 0, smooth: 0 };
      for (const p of (gl.info.programs ?? []) as unknown as { fragmentShader: WebGLShader }[]) {
        const src = ctx.getShaderSource(p.fragmentShader) ?? "";
        if (!src.includes("float getShadow( sampler2DShadow")) continue;
        out.shadowed++;
        if (src.includes("le:smooth-pcf") && !/getShadow\( sampler2DShadow[\s\S]*?interleavedGradientNoise\( gl_FragCoord[\s\S]*?#elif defined\( SHADOWMAP_TYPE_VSM/.test(src)) out.smooth++;
      }
      return out;
    });
    await expect.poll(async () => (await shadowPrograms()).shadowed, { timeout: 60_000 }).toBeGreaterThan(0);
    const s = await shadowPrograms();
    expect(s.smooth).toBe(s.shadowed);
    // The city: instanced rings carrying each building's look, with setback towers and plant rooms, under aerial perspective.
    const city = await page.evaluate(() => {
      const rings: { kinds: number[]; air: number }[] = [];
      window.__livingEnterpriseScene!.getObjectByName("world-backdrop")?.traverse((o) => {
        const m = o as import("three").InstancedMesh;
        if (!m.isInstancedMesh || !m.instanceColor) return;
        const kinds = new Set<number>();
        for (let i = 0; i < m.count; i++) kinds.add(Math.round(m.instanceColor.getZ(i) * 2));
        const u = (m.material as import("three").ShaderMaterial).uniforms;
        rings.push({ kinds: [...kinds].sort(), air: u?.uAirDist?.value ?? 0 });
      });
      return rings;
    });
    expect(city.length).toBeGreaterThanOrEqual(5);
    for (const r of city) { expect(r.kinds).toEqual([0, 1, 2]); expect(r.air).toBeGreaterThan(0); }
    expect(errors).toEqual([]);
  });

  /**
   * look-2: no banding on the rugs. What lies flat on a floor (the desks' light pools, blob shadows, rings, halos: transparent,
   * drawn over the floor without writing depth) must show whole on the surface it lies on, never on every other row: a depth tie
   * between it and the rug under it drew as horizontal stair-steps in every capture. Measured from pixels: the picture with the
   * overlays against the same picture without them; a "skipped" pixel gets none of the overlay's light while the rows just above
   * and below it, on the same surface (same colour without the overlays), get plenty. At three distances from a working desk.
   */
  test("what lies on the floor shows whole on the rug under it: no banding", async ({ page }) => {
    test.setTimeout(240_000);
    const errors = collectErrors(page);
    await boot(page);
    await page.evaluate(() => { const s = window.__livingEnterpriseStore!.getState(); s.setIntro("done"); s.setReducedMotion(true); });
    // The mission's approval step: its worker's desk has a lit pool on its team's rug, with rugs and other desks around it.
    const at = await page.evaluate(() => {
      const s = window.__livingEnterpriseStore!.getState();
      const m = s.missions[0];
      const ask = m.events.find((e) => e.type === "approval.requested");
      if (!ask || ask.type !== "approval.requested") throw new Error("the first mission asks for no approval");
      const step = m.steps.find((x) => x.id === ask.stepId)!;
      s.startMission(m.id); s.pause(); s.seek(ask.t + 1000); s.setAutoPilot(false);
      return { id: step.workerId };
    });
    const overlays = (show: boolean) => page.evaluate((on) => {
      const v = window.__livingEnterpriseCamera!.position.clone();
      const m4 = window.__livingEnterpriseCamera!.matrixWorld.clone();
      window.__livingEnterpriseScene!.traverse((o) => {
        if (!on) {
          const m = o as import("three").Mesh;
          const mat = m.material as import("three").Material | undefined;
          if (!m.isMesh || !mat || Array.isArray(mat) || !mat.transparent || mat.depthWrite || !m.visible || (m as unknown as { isSkinnedMesh?: boolean }).isSkinnedMesh) return;
          m.geometry.computeBoundingBox();
          const bb = m.geometry.boundingBox!;
          const inst = m as unknown as import("three").InstancedMesh;
          m4.copy(m.matrixWorld);
          if (inst.isInstancedMesh && inst.count > 0) { const im = m4.clone(); inst.getMatrixAt(0, im); m4.multiply(im); }
          let y0 = Infinity; let y1 = -Infinity;
          for (let i = 0; i < 8; i++) { v.set(i & 1 ? bb.max.x : bb.min.x, i & 2 ? bb.max.y : bb.min.y, i & 4 ? bb.max.z : bb.min.z).applyMatrix4(m4); y0 = Math.min(y0, v.y); y1 = Math.max(y1, v.y); }
          // Flat (under 6 cm thick) and within 6 cm over a walking surface (floors every 4.6 m).
          const over = ((y0 % 4.6) + 4.6) % 4.6;
          if (y1 - y0 < 0.06 && over < 0.06) { o.visible = false; o.userData.lookHidden = true; }
        } else if (o.userData.lookHidden) { o.visible = true; delete o.userData.lookHidden; }
      });
    }, show);
    const frames = async (n: number) => {
      const f0 = await page.evaluate(() => window.__le_scene!.frame);
      await expect.poll(() => page.evaluate(() => window.__le_scene!.frame), { timeout: 30_000, intervals: [100] }).toBeGreaterThanOrEqual(f0 + n);
    };
    const report: Record<string, { lit: number; skipped: number }> = {};
    for (const [shot, d, h] of [["close", 1.7, 1.45], ["mid", 4.5, 2.4], ["far", 13, 6]] as const) {
      await page.evaluate(({ id, d, h }) => {
        type Root = { getState(): { controls: { setLookAt(...v: [number, number, number, number, number, number, boolean]): Promise<void> } } };
        const s = window.__livingEnterpriseStore!.getState();
        const w = [...s.workers, ...s.humans].find((x) => x.id === id)!;
        const [x, y, z] = w.workstation.position;
        const r = w.workstation.rotationY;
        const holder = window.__livingEnterpriseScene!.children.find((c) => (c as unknown as { __r3f?: { root?: Root } }).__r3f?.root) as unknown as { __r3f: { root: Root } };
        void holder.__r3f.root.getState().controls.setLookAt(x + Math.sin(r + 0.62) * d, (y ?? 0) + h, z + Math.cos(r + 0.62) * d, x, (y ?? 0) + 1.05, z, false);
      }, { id: at.id, d, h });
      await frames(20);
      const withOverlays = (await page.screenshot()).toString("base64");
      await overlays(false);
      await frames(8);
      const without = (await page.screenshot()).toString("base64");
      await overlays(true);
      report[shot] = await page.evaluate(async ([a64, b64]) => {
        const read = async (s: string) => {
          const img = new Image();
          img.src = `data:image/png;base64,${s}`;
          await img.decode();
          const c = document.createElement("canvas");
          c.width = img.width; c.height = img.height;
          const ctx = c.getContext("2d")!;
          ctx.drawImage(img, 0, 0);
          return { d: ctx.getImageData(0, 0, c.width, c.height).data, w: img.width, h: img.height };
        };
        const A = await read(a64);
        const B = await read(b64);
        const { w, h } = A;
        const add = new Float32Array(w * h);
        for (let i = 0; i < w * h; i++) add[i] = Math.max(A.d[i * 4] - B.d[i * 4], A.d[i * 4 + 1] - B.d[i * 4 + 1], A.d[i * 4 + 2] - B.d[i * 4 + 2]);
        const L = (i: number) => 0.2126 * B.d[i * 4] + 0.7152 * B.d[i * 4 + 1] + 0.0722 * B.d[i * 4 + 2];
        let lit = 0; let skipped = 0;
        for (let y = 3; y < h - 3; y++) for (let x = 0; x < w; x++) {
          const i = y * w + x;
          if (add[i] > 6) lit++;
          if (add[i] >= 1.5) continue;
          let up = false; let down = false;
          for (let k = 1; k <= 3; k++) {
            if (add[i - k * w] > 6 && Math.abs(L(i - k * w) - L(i)) < 3) up = true;
            if (add[i + k * w] > 6 && Math.abs(L(i + k * w) - L(i)) < 3) down = true;
          }
          if (up && down) skipped++;
        }
        return { lit, skipped };
      }, [withOverlays, without]);
    }
    console.log(`[look] floor overlays, lit / skipped px: ${JSON.stringify(report)}`);
    // Not vacuous: the overlays light a real part of the picture.
    expect(Object.values(report).reduce((n, r) => n + r.lit, 0)).toBeGreaterThan(20_000);
    // Measured with the felt offset reverted (finishes.ts COVERING_OFFSET units 0): 1.7 % (mid) and 3.7 % (far) of the lit pixels
    // skipped, and close up the pools lit 71k px instead of 168k; with it 0.02-0.1 % over two runs (thin legitimate edges: a
    // rim, a chair leg over the light). The bar sits between the two, under a quarter of the smallest broken reading.
    for (const [shot, r] of Object.entries(report)) expect(r.skipped / Math.max(1, r.lit), shot).toBeLessThan(0.004);
    expect(errors).toEqual([]);
  });

  /**
   * look-2, for the review against the owner's bar (tmp/le-hero-r3/01, 04, 09): the overview with the hero mission at its first
   * handoff, each floor, and the follow view, at 1440x900 into tmp/le-fix/look/ (gitignored). The camera is the app's own preset each
   * time, held still before the shot.
   */
  test("captures the overview, the floors and the follow view for the review", async ({ page }) => {
    test.setTimeout(240_000);
    const errors = collectErrors(page);
    await page.addInitScript(() => localStorage.setItem("living-enterprise.display", JSON.stringify({ preset: "watch" })));
    await boot(page);
    await page.evaluate(() => window.__livingEnterpriseStore!.getState().setIntro("done"));
    await page.waitForFunction(() => !!window.__le_scene?.ready, null, { timeout: 60_000 });
    // The intro's title card holds 3.5 s on "done" and fades over 0.8 s (ui/IntroOverlay.tsx): it is not part of the office.
    // Shot inside that window it read as a faint "DIGITAL WORKFORCE — LIVING ENTERPRISE" on the floor (polish Request 4).
    await expect(page.getByTestId("intro-title-card")).toBeHidden({ timeout: 30_000 });
    const out = resolve(process.cwd(), "../../tmp/le-fix/look");
    mkdirSync(out, { recursive: true });
    const hero = await page.evaluate(() => {
      const s = window.__livingEnterpriseStore!.getState();
      const m = s.missions[0];
      const people = new Set(s.humans.map((h) => h.id));
      const handoff = m.events.find((e) => e.type === "handoff" && !people.has(e.from));
      if (!handoff) throw new Error("the first mission hands no work from a digital worker");
      return { id: m.id, t: handoff.t };
    });
    const still = async () => {
      // Still: two reads of the rendered camera a few frames apart within 2 cm, then a few frames more.
      await expect.poll(async () => {
        const a = await page.evaluate(() => ({ f: window.__le_scene!.frame, p: window.__livingEnterpriseCamera!.position.toArray() }));
        await expect.poll(() => page.evaluate(() => window.__le_scene!.frame), { timeout: 20_000, intervals: [100] }).toBeGreaterThanOrEqual(a.f + 4);
        const b = await page.evaluate(() => window.__livingEnterpriseCamera!.position.toArray());
        return Math.hypot(a.p[0] - b[0], a.p[1] - b[1], a.p[2] - b[2]);
      }, { timeout: 40_000, intervals: [250] }).toBeLessThan(0.02);
      await page.waitForTimeout(1200);
    };
    const shots: [string, string][] = [["overview", "executive-overview"], ["floor-0", "floor-0"], ["floor-1", "floor-1"], ["floor-2", "floor-2"]];
    for (const [file, preset] of shots) {
      await page.evaluate(({ id, t, preset }) => { const s = window.__livingEnterpriseStore!.getState(); s.setAutoPilot(false); s.startMission(id); s.pause(); s.seek(t + 1500); s.setCameraPreset(preset as never); }, { ...hero, preset });
      await still();
      await page.screenshot({ path: `${out}/${file}.png` });
    }
    await page.evaluate(({ id, t }) => { const s = window.__livingEnterpriseStore!.getState(); s.startMission(id); s.pause(); s.seek(t); s.setCameraPreset("follow-workflow"); }, hero);
    await still();
    await page.screenshot({ path: `${out}/follow.png` });
    expect(errors).toEqual([]);
  });
});
