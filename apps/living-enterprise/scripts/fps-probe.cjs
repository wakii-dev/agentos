#!/usr/bin/env node
/**
 * FPS + draw-call probe (spec R-30, T-10). Drives the real page in a headed Chromium on the machine's GPU
 * (ANGLE: D3D11 on Windows, Metal on macOS), puts the camera on each scenario through the DEV store,
 * waits for it to settle, then counts frames for a few seconds. Draw calls come from the scene's own
 * per-frame counters (`window.__le_scene.render`, every pass of the frame: shadow, scene, post-FX).
 *
 *   node scripts/fps-probe.cjs --size 1440x900 --min-fps 45 --target-calls 250 [--split-target-calls 300]
 *        [--url http://127.0.0.1:5290] [--qualities smooth,auto,high] [--gate smooth,high]
 *        [--views default,tower-section,...] [--settle-ms 5000] [--measure-ms 6000]
 *        [--out test-results/fps-probe.json] [--captures <dir>] [--gpu-timers] [--headless] [--uncapped] [--dpr 1]
 *
 * Exit code 1 when any scenario of a gated quality runs under --min-fps (the hard gate). Gated by default:
 * Smooth ("Mu?t", the guaranteed profile on any machine, owner 2026-11-08) and High (R-30: high quality on
 * the mainstream machine); "auto" is measured and reported, not gated (it adapts to the machine). Draw calls over
 * their target only print a warning and are written to the JSON (R-30: a target, not a gate). The JSON
 * records the machine (OS, CPU, GPU renderer, browser) so a number is never read without where it was
 * measured. `--gpu-timers` adds GPU milliseconds per render pass (EXT_disjoint_timer_query_webgl2); the
 * timer queries cost frame rate, so fps from such a run is not the gate's number. `--dpr` is the page's
 * devicePixelRatio (Playwright's deviceScaleFactor; 1 by default, as on the Windows machine of the earlier
 * gates): `--dpr 2` measures what a Retina screen asks of the GPU.
 *
 * Needs the DEV handles (store, renderer, scene counters): `npm run dev`, or a production build that keeps
 * them for measuring (React's production build, minified; see the R3-1 perf handoff). Executives see the
 * production build: quote its numbers, with the dev server's beside them.
 */
const { chromium } = require("@playwright/test");
const fs = require("fs");
const os = require("os");
const path = require("path");

function args(argv) {
  const o = { size: "1440x900", minFps: 45, targetCalls: 250, splitTargetCalls: 300, url: "http://127.0.0.1:5290", qualities: "smooth,auto,high", gate: "smooth,high", views: null, settleMs: 5000, measureMs: 6000, out: "test-results/fps-probe.json", captures: null, gpuTimers: false, headless: false, uncapped: false, dpr: 1 };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i].replace(/^--/, "").replace(/-([a-z])/g, (_, c) => c.toUpperCase());
    if (k === "gpuTimers" || k === "headless" || k === "uncapped") { o[k] = true; continue; }
    if (!(k in o)) throw new Error(`fps-probe: unknown option ${argv[i]}`);
    const v = argv[++i];
    o[k] = typeof o[k] === "number" ? Number(v) : v;
  }
  const [w, h] = o.size.split("x").map(Number);
  return { ...o, w, h, qualities: o.qualities.split(","), gate: o.gate ? o.gate.split(",") : [], views: o.views ? o.views.split(",") : null };
}

/**
 * Scenarios. `enter` runs in the page and puts the scene there; `leave` puts it back. A scenario whose
 * feature is not built yet (its store action missing) is reported as skipped, not measured.
 */
const SCENARIOS = [
  { name: "default", enter: () => window.__livingEnterpriseStore.getState().setCameraPreset("executive-overview") },
  { name: "tower-section", enter: () => window.__livingEnterpriseStore.getState().setCameraPreset("tower-section") },
  { name: "floor-0", enter: () => window.__livingEnterpriseStore.getState().setCameraPreset("floor-0") },
  { name: "floor-1", enter: () => window.__livingEnterpriseStore.getState().setCameraPreset("floor-1") },
  { name: "floor-2", enter: () => window.__livingEnterpriseStore.getState().setCameraPreset("floor-2") },
  { name: "walk-floor0", enter: () => window.__le_walkStore.getState().enter(0), leave: () => window.__le_walkStore.getState().exit() },
  { name: "walk-floor2", enter: () => window.__le_walkStore.getState().enter(2), leave: () => window.__le_walkStore.getState().exit() },
  {
    name: "follow-workflow",
    enter: () => { const s = window.__livingEnterpriseStore.getState(); const id = s.missions[0].id; s.selectMission(id); s.startMission(id); window.__livingEnterpriseStore.getState().setCameraPreset("follow-workflow"); },
    leave: () => { const s = window.__livingEnterpriseStore.getState(); s.reset(); s.setCameraPreset("executive-overview"); },
  },
  {
    name: "presentation",
    enter: () => window.__livingEnterpriseStore.getState().setPresentation({ active: true, scene: 0 }),
    leave: () => { const s = window.__livingEnterpriseStore.getState(); s.setPresentation({ active: false, scene: 0 }); s.reset(); s.setCameraPreset("executive-overview"); },
  },
  { name: "xray", needs: "setXray", enter: () => window.__livingEnterpriseStore.getState().setXray(true), leave: () => window.__livingEnterpriseStore.getState().setXray(false) },
  { name: "day", needs: "startDay", enter: () => window.__livingEnterpriseStore.getState().startDay(Date.now()), leave: () => window.__livingEnterpriseStore.getState().stopDay() },
];

/** Frames, frame times and the scene's own draw-call counters over `ms`. Runs in the page. */
async function measureInPage(ms) {
  const deltas = [];
  let calls = 0, tris = 0, samples = 0;
  const t0 = performance.now();
  let last = t0, lastFrame = -1;
  await new Promise((done) => {
    const tick = () => {
      const now = performance.now();
      deltas.push(now - last); last = now;
      const r = (window.__le_scene && window.__le_scene.render) || window.__le_probeRender;
      if (r && r.frame !== lastFrame) { calls += r.calls; tris += r.triangles; samples++; lastFrame = r.frame; }
      if (now - t0 < ms) requestAnimationFrame(tick); else done();
    };
    requestAnimationFrame(tick);
  });
  const secs = (performance.now() - t0) / 1000;
  deltas.shift();
  const sorted = [...deltas].sort((a, b) => a - b);
  const pct = (p) => +sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * p))].toFixed(1);
  const el = document.querySelector("[data-render-tier]");
  return {
    fps: +(deltas.length / secs).toFixed(1), p50Ms: pct(0.5), p95Ms: pct(0.95), worstMs: Math.round(sorted[sorted.length - 1] || 0),
    calls: samples ? Math.round(calls / samples) : null, triangles: samples ? Math.round(tris / samples) : null,
    tier: el ? el.getAttribute("data-render-tier") : null, fx: window.__livingEnterpriseFx ? window.__livingEnterpriseFx.tier : null,
    // Share of the screen's device pixels the scene is drawn with (per axis): 1 = native.
    share: (() => { const c = window.__livingEnterpriseGL && window.__livingEnterpriseGL.domElement; return c ? +(c.width / (c.clientWidth * devicePixelRatio)).toFixed(3) : null; })(),
  };
}

/** Longest frame while the scenario is entered (a floor build, a shader compile). Runs in the page. */
function hitchInPage(ms) {
  return new Promise((done) => {
    let last = performance.now(); const t0 = last; let worst = 0;
    const tick = () => { const now = performance.now(); worst = Math.max(worst, now - last); last = now; if (now - t0 < ms) requestAnimationFrame(tick); else done(Math.round(worst)); };
    requestAnimationFrame(tick);
  });
}

/** Optional GPU ms per render pass: wraps the renderer's render calls in TIME_ELAPSED queries. Runs in the page. */
function installGpuTimers() {
  const gl = window.__livingEnterpriseGL; const c = gl.getContext();
  const ext = c.getExtension("EXT_disjoint_timer_query_webgl2");
  if (!ext) return false;
  const P = { pool: [], pending: [], active: null, stats: {}, on: false };
  window.__leGpuTimers = P;
  const end = () => { if (!P.active) return; c.endQuery(ext.TIME_ELAPSED_EXT); P.pending.push(P.active); P.active = null; };
  const begin = (label) => { if (!P.on) return; end(); const q = P.pool.pop() || c.createQuery(); c.beginQuery(ext.TIME_ELAPSED_EXT, q); P.active = { q, label }; };
  P.poll = () => {
    const disjoint = c.getParameter(ext.GPU_DISJOINT_EXT);
    while (P.pending.length && c.getQueryParameter(P.pending[0].q, c.QUERY_RESULT_AVAILABLE)) {
      const p = P.pending.shift(); const ns = c.getQueryParameter(p.q, c.QUERY_RESULT); P.pool.push(p.q);
      if (disjoint) continue;
      (P.stats[p.label] = P.stats[p.label] || { ms: 0 }).ms += ns / 1e6;
    }
  };
  const label = (scene) => {
    const rt = gl.getRenderTarget();
    const size = rt ? `${rt.width}x${rt.height}${rt.samples ? `x${rt.samples}msaa` : ""}` : "screen";
    if (scene === window.__livingEnterpriseScene) return `scene>${size}`;
    const m = scene.isMesh ? scene.material : scene.children && scene.children[0] && scene.children[0].material;
    return `${(m && (m.name || m.type)) || scene.type}>${size}`;
  };
  let current = null;
  const render = gl.render.bind(gl);
  gl.render = (scene, camera) => { current = label(scene); begin(current); render(scene, camera); end(); current = null; };
  const sm = gl.shadowMap; const smRender = sm.render.bind(sm);
  sm.render = (lights, scene, camera) => {
    const live = sm.enabled && (sm.autoUpdate || sm.needsUpdate) && lights.length > 0;
    if (live) begin("shadow");
    smRender(lights, scene, camera);
    if (live && current) begin(current);
  };
  return true;
}

async function gpuPasses(page, ms) {
  return page.evaluate(async (ms) => {
    const P = window.__leGpuTimers; P.stats = {}; P.on = true;
    let frames = 0; const t0 = performance.now();
    await new Promise((done) => { const tick = () => { frames++; P.poll(); if (performance.now() - t0 < ms) requestAnimationFrame(tick); else done(); }; requestAnimationFrame(tick); });
    P.on = false; await new Promise((r) => setTimeout(r, 300)); P.poll();
    const out = {}; let total = 0;
    for (const [k, v] of Object.entries(P.stats)) { out[k] = +(v.ms / frames).toFixed(2); total += v.ms / frames; }
    return { totalMs: +total.toFixed(2), passes: out };
  }, ms);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const o = args(process.argv.slice(2));
  const angle = { win32: "d3d11", darwin: "metal" }[process.platform] || "default";
  // --uncapped: no vsync and no frame-rate limit, for a display that caps the rate (a remote desktop runs at ~32 Hz).
  // It measures what the machine can draw, not what a local 60 Hz screen shows; the JSON says which it was.
  const extra = o.uncapped ? ["--disable-gpu-vsync", "--disable-frame-rate-limit"] : [];
  const browser = await chromium.launch({ headless: o.headless, args: ["--use-gl=angle", `--use-angle=${angle}`, "--enable-gpu", "--ignore-gpu-blocklist", ...extra] });
  const page = await browser.newPage({ viewport: { width: o.w, height: o.h }, deviceScaleFactor: o.dpr });
  await page.goto(o.url);
  await page.waitForFunction(() => !!window.__livingEnterpriseStore && !!window.__livingEnterpriseGL, null, { timeout: 120000 });
  const renderer = await page.evaluate(() => { const c = window.__livingEnterpriseGL.getContext(); const e = c.getExtension("WEBGL_debug_renderer_info"); return e ? c.getParameter(e.UNMASKED_RENDERER_WEBGL) : null; });
  if (!renderer || /swiftshader|llvmpipe|software/i.test(renderer)) throw new Error(`fps-probe: no GPU renderer (${renderer}); FPS on a software renderer means nothing`);
  await page.evaluate(() => { const s = window.__livingEnterpriseStore.getState(); s.setIntro("done"); s.setAutoPilot(false); });
  // A build without the scene's frame counters (before T-10): sum the renderer's own counters per frame instead.
  const ownCounters = await page.waitForFunction(() => !!(window.__le_scene && window.__le_scene.render), null, { timeout: 15000 }).then(() => true, () => false);
  if (!ownCounters) await page.evaluate(() => { const gl = window.__livingEnterpriseGL; gl.info.autoReset = false; const loop = () => { const r = gl.info.render; window.__le_probeRender = { calls: r.calls, triangles: r.triangles, frame: (window.__le_probeRender ? window.__le_probeRender.frame : 0) + 1 }; gl.info.reset(); requestAnimationFrame(loop); }; requestAnimationFrame(loop); });
  const timers = o.gpuTimers ? await page.evaluate(installGpuTimers) : false;
  const machine = { os: `${os.type()} ${os.release()}`, cpu: os.cpus()[0] && os.cpus()[0].model, cores: os.cpus().length, memGb: Math.round(os.totalmem() / 2 ** 30), gpu: renderer, browser: `Chromium ${browser.version()}`, size: o.size, headless: o.headless, uncapped: o.uncapped, dpr: await page.evaluate(() => devicePixelRatio) };
  const result = { at: new Date().toISOString(), url: o.url, counters: ownCounters ? "__le_scene.render" : "gl.info per rAF", machine, minFps: o.minFps, targetCalls: o.targetCalls, splitTargetCalls: o.splitTargetCalls, gate: o.gate, gpuTimers: timers, rows: [], warnings: [], failures: [] };
  if (o.captures) fs.mkdirSync(o.captures, { recursive: true });
  const scenarios = SCENARIOS.filter((s) => !o.views || o.views.includes(s.name));
  for (const quality of o.qualities) {
    await page.evaluate((q) => window.__livingEnterpriseStore.getState().setQuality(q), quality);
    await sleep(3000);
    for (const sc of scenarios) {
      const has = sc.needs ? await page.evaluate((k) => typeof window.__livingEnterpriseStore.getState()[k] === "function", sc.needs) : true;
      if (!has) { result.rows.push({ quality, view: sc.name, skipped: `store has no ${sc.needs} yet` }); continue; }
      const hitch = page.evaluate(hitchInPage, Math.min(o.settleMs, 4000));
      await page.evaluate(`(${sc.enter})()`);
      const switchWorstMs = await hitch;
      await sleep(Math.max(0, o.settleMs - 4000));
      const m = await page.evaluate(measureInPage, o.measureMs);
      const row = { quality, view: sc.name, ...m, switchWorstMs };
      if (timers) row.gpu = await gpuPasses(page, 3000);
      if (o.captures) await page.screenshot({ path: path.join(o.captures, `${sc.name}-${quality}.png`) });
      const target = sc.name === "split" ? o.splitTargetCalls : o.targetCalls;
      if (row.calls !== null && row.calls > target) { row.overTarget = target; result.warnings.push(`${quality} ${sc.name}: ${row.calls} draw calls > target ${target}`); }
      if (o.gate.includes(quality) && row.fps < o.minFps) result.failures.push(`${quality} ${sc.name}: ${row.fps} fps < ${o.minFps}`);
      result.rows.push(row);
      console.log(`${quality.padEnd(7)} ${sc.name.padEnd(16)} ${String(row.fps).padStart(5)} fps  p50 ${row.p50Ms} ms  p95 ${row.p95Ms} ms  worst ${row.worstMs} ms  switch ${switchWorstMs} ms  ${row.calls} calls  ${row.tier}/${row.fx}  px ${row.share}${timers ? `  gpu ${row.gpu.totalMs} ms` : ""}`);
      if (sc.leave) await page.evaluate(`(${sc.leave})()`);
      else await page.evaluate(() => window.__livingEnterpriseStore.getState().setCameraPreset("executive-overview"));
      await sleep(1500);
    }
  }
  result.floorCheck = await page.evaluate(() => { const r = window.__le_floorCheck ? window.__le_floorCheck() : null; const n = (v) => (Array.isArray(v) ? v.length : v); return r && { violations: n(r.violations), unowned: n(r.unowned) }; }).catch(() => null);
  await browser.close();
  fs.mkdirSync(path.dirname(path.resolve(o.out)), { recursive: true });
  fs.writeFileSync(o.out, JSON.stringify(result, null, 2));
  for (const w of result.warnings) console.warn(`warning: ${w}`);
  for (const f of result.failures) console.error(`FAIL: ${f}`);
  console.log(`${result.rows.length} rows -> ${o.out}; machine: ${machine.gpu}`);
  process.exit(result.failures.length ? 1 : 0);
}

main().catch((e) => { console.error(e); process.exit(2); });
