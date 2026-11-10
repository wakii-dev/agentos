/**
 * Flash and flicker measurement for the 3D office (crisp slice, owner 2026-11-08: "đèn chớp chớp nhức mắt").
 *
 * With the camera held still, every frame the page draws to the screen is sampled in the page itself (the
 * renderer's `render` is wrapped: after a draw to the screen the canvas is scaled into a small 2D canvas in
 * the same task, before the browser composites it), cut into square cells, and each cell's mean relative
 * luminance (WCAG 2.x, linear sRGB) is kept per frame. Then, per cell:
 *
 *   flashes   WCAG 2.3.1 general flash: a pair of opposing changes of relative luminance of at least 0.1
 *             where the darker side is below 0.8. Counted in the worst 1-second window.
 *   soft      the same count on CIE lightness (L*, 0..100, of Y + FLARE_Y) with a step of SOFT_STEP_L: a blink
 *             that is too dim to be a WCAG flash still shows as a blink on a dark office.
 *   rate      the soft rule's opposing-change pairs per second over the whole recording (a steady 3.7 Hz blink
 *             reads 3.7 here where the worst-second count rounds down to 3).
 *   jump      per frame pair, on cells twice as wide (people and fine edges average out), the share of the screen
 *             whose lightness moved by JUMP_L or more in one frame
 *             (something abrupt and bright), and `shift`, the share that moved by SHIFT_L or more (a quieter
 *             whole-picture pop: the resolution, AO or bloom switching).
 *
 * Nothing here depends on the app's internals beyond the DEV handles (renderer, store, camera).
 */
import type { Page } from "@playwright/test";

export const WCAG_STEP_Y = 0.1;
export const SOFT_STEP_L = 6;
export const JUMP_L = 12;
/** A whole-picture shift: this much L* in one frame over a large share of the screen (a tier or resolution pop). */
export const SHIFT_L = 3;
/**
 * Lightness is read on Y + FLARE_Y, not Y: a screen never shows true black (its own black level and the room's light on
 * it are about 1 % of white), so a change between two near-blacks is not the blink L* alone would call it.
 */
export const FLARE_Y = 0.01;

export interface FlashBlob {
  /** Bounding box in CSS pixels. */
  x: number; y: number; w: number; h: number;
  cells: number;
  /** Worst cell of the blob: WCAG flashes and soft blinks in its worst second, its luminance range. */
  flashes: number; soft: number; rate: number; minY: number; maxY: number;
}

export interface FlickerReport {
  frames: number;
  seconds: number;
  fps: number;
  cellCss: number;
  cols: number; rows: number;
  /** Worst cell anywhere. */
  maxFlashesPerS: number;
  maxSoftPerS: number;
  /** Highest steady blink rate of any cell (soft rule), per second. */
  maxRatePerS: number;
  /** Cells over 3 per second. */
  flashingCells: number;
  softCells: number;
  /** Largest share of the screen that jumped by JUMP_L in one frame, and when (ms from the start). */
  maxJumpShare: number;
  maxJumpAtMs: number;
  /** Largest share of the screen that moved by SHIFT_L in one frame, and when. */
  maxShiftShare: number;
  maxShiftAtMs: number;
  /** Largest one-frame change of the whole screen's mean lightness (L*). */
  maxMeanStepL: number;
  /** Regions blinking more than once a second (soft), largest first. */
  blobs: FlashBlob[];
}

/** Puts the camera on a preset (null: where it is going now) and waits until it stops moving, with the attract loop off. */
export async function holdStill(page: Page, preset: string | null): Promise<void> {
  await page.evaluate((p) => {
    const s = window.__livingEnterpriseStore!.getState();
    s.setAutoPilot(false);
    if (p) s.setCameraPreset(p as Parameters<typeof s.setCameraPreset>[0]);
  }, preset);
  await page.waitForFunction(() => {
    const c = window.__livingEnterpriseCamera;
    if (!c) return false;
    const w = window as unknown as { __flk?: { p: number[]; n: number } };
    const p = [c.position.x, c.position.y, c.position.z, c.quaternion.x, c.quaternion.y, c.quaternion.z];
    const last = w.__flk?.p;
    const still = !!last && p.every((v, i) => Math.abs(v - last[i]) < 1e-4);
    w.__flk = { p, n: still ? (w.__flk?.n ?? 0) + 1 : 0 };
    return w.__flk.n >= 10;
  }, null, { timeout: 30_000, polling: 100 });
}

/**
 * Takes every person out of the picture, or puts them back, by camera layer: the figures at the desks (`worker-<id>`),
 * in the lobby (`lobby-visitor-*`) and in the meeting rooms (`meeting-guest-*`), and any other skinned figure. What is
 * left to measure is the light: a person walking or typing in front of a cell is motion, not a flash.
 */
export async function showPeople(page: Page, on: boolean): Promise<number> {
  return page.evaluate((visible) => {
    const person = /^(worker-|lobby-visitor-|meeting-guest-)/;
    let n = 0;
    window.__livingEnterpriseScene!.traverse((o) => {
      if (!person.test(o.name) && !(o as { isSkinnedMesh?: boolean }).isSkinnedMesh) return;
      o.traverse((c) => c.layers.set(visible ? 0 : 31));
      n++;
    });
    return n;
  }, on);
}

/**
 * What the scene's own raycaster (R3F's, through any object's `__r3f` root) hits under CSS point (x, y), nearest first:
 * "group<…" names, so a failing region names the part that blinks.
 */
export async function partsAt(page: Page, x: number, y: number): Promise<string[]> {
  return page.evaluate(([px, py]) => {
    type Root = { getState(): { raycaster: import("three").Raycaster; camera: import("three").Camera } };
    const scene = window.__livingEnterpriseScene!;
    const holder = scene.children.find((c) => (c as unknown as { __r3f?: { root?: Root } }).__r3f?.root) as unknown as { __r3f: { root: Root } } | undefined;
    if (!holder) return [];
    const { raycaster, camera } = holder.__r3f.root.getState();
    const r = window.__livingEnterpriseGL!.domElement.getBoundingClientRect();
    // setFromCamera reads only x and y of its point.
    raycaster.setFromCamera({ x: ((px - r.left) / r.width) * 2 - 1, y: -((py - r.top) / r.height) * 2 + 1 } as import("three").Vector2, camera);
    return raycaster.intersectObject(scene, true).slice(0, 4).map((h) => {
      const path: string[] = [];
      for (let o: import("three").Object3D | null = h.object; o && path.length < 3; o = o.parent) if (o.name) path.push(o.name);
      return path.join("<") || h.object.type;
    });
  }, [x, y] as const);
}

/** The worst regions of a report with what is drawn there, for a failure message. */
export async function describeBlobs(page: Page, r: FlickerReport, n = 4): Promise<string> {
  const out: string[] = [];
  for (const b of r.blobs.slice(0, n)) {
    const parts = await partsAt(page, b.x + b.w / 2, b.y + b.h / 2);
    out.push(`${b.w}×${b.h}@${b.x},${b.y} wcag ${b.flashes}/s soft ${b.soft}/s steady ${b.rate}/s Y ${b.minY}–${b.maxY} [${parts.join(" | ")}]`);
  }
  return out.join("; ");
}

/** The render size against the screen: how much of the device's pixels the scene is drawn with. */
export async function renderState(page: Page): Promise<{ bufferW: number; bufferH: number; cssW: number; cssH: number; devicePixelRatio: number; share: number; tier: string | null; fx: string | null }> {
  return page.evaluate(() => {
    const c = window.__livingEnterpriseGL!.domElement;
    const tier = document.querySelector("[data-render-tier]")?.getAttribute("data-render-tier") ?? null;
    return {
      bufferW: c.width, bufferH: c.height, cssW: c.clientWidth, cssH: c.clientHeight, devicePixelRatio: window.devicePixelRatio,
      share: +(c.width / (c.clientWidth * window.devicePixelRatio)).toFixed(3), tier, fx: window.__livingEnterpriseFx?.tier ?? null,
    };
  });
}

/** Samples every frame drawn to the screen for `ms` and returns the flash report. */
export async function recordFlicker(page: Page, ms = 6000, cellCss = 4): Promise<FlickerReport> {
  return page.evaluate(measureInPage, { ms, cellCss, wcag: WCAG_STEP_Y, soft: SOFT_STEP_L, jump: JUMP_L, shift: SHIFT_L, flare: FLARE_Y });
}

/** Runs in the page; self-contained (no imports, no outer names). */
async function measureInPage(o: { ms: number; cellCss: number; wcag: number; soft: number; jump: number; shift: number; flare: number }): Promise<FlickerReport> {
  const gl = window.__livingEnterpriseGL!;
  const canvas = gl.domElement;
  // Samples per cell side: the browser's high-quality scaling averages the 4 CSS px (8 device px) behind each sample.
  const SUB = 2;
  const cols = Math.floor(canvas.clientWidth / o.cellCss);
  const rows = Math.floor(canvas.clientHeight / o.cellCss);
  const sample = document.createElement("canvas");
  sample.width = cols * SUB;
  sample.height = rows * SUB;
  const ctx = sample.getContext("2d")!;
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  const lin = new Float32Array(256);
  for (let i = 0; i < 256; i++) { const c = i / 255; lin[i] = c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; }
  const frames: Float32Array[] = [];
  const times: number[] = [];
  let lastStamp = -1;
  const grab = () => {
    const stamp = document.timeline.currentTime as number;
    if (stamp === lastStamp) return;
    lastStamp = stamp;
    const k = canvas.width / canvas.clientWidth;
    ctx.drawImage(canvas, 0, 0, cols * o.cellCss * k, rows * o.cellCss * k, 0, 0, sample.width, sample.height);
    const px = ctx.getImageData(0, 0, sample.width, sample.height).data;
    const cell = new Float32Array(cols * rows);
    for (let y = 0; y < sample.height; y++) {
      const row = ((y / SUB) | 0) * cols;
      for (let x = 0; x < sample.width; x++) {
        const i = (y * sample.width + x) * 4;
        cell[row + ((x / SUB) | 0)] += 0.2126 * lin[px[i]] + 0.7152 * lin[px[i + 1]] + 0.0722 * lin[px[i + 2]];
      }
    }
    for (let i = 0; i < cell.length; i++) cell[i] /= SUB * SUB;
    frames.push(cell);
    times.push(performance.now());
  };
  const render = gl.render;
  gl.render = function (scene, camera) {
    render.call(gl, scene, camera);
    if (gl.getRenderTarget() === null) grab();
  };
  const t0 = performance.now();
  await new Promise((r) => setTimeout(r, o.ms));
  gl.render = render;
  const seconds = (performance.now() - t0) / 1000;

  const L = (y0: number) => { const y = y0 + o.flare; return y > 0.008856 ? 116 * Math.cbrt(y) - 16 : 903.3 * y; };
  const n = cols * rows;
  /** Most opposing-change pairs inside any 1 s window, for one cell's series and one step rule. */
  const worstSecond = (vals: number[], step: number, wcag: boolean): [number, number] => {
    const at: number[] = [];
    let dir = 0;
    let lo = vals[0];
    let hi = vals[0];
    for (let f = 1; f < vals.length; f++) {
      const v = vals[f];
      if (dir !== 1 && v - lo >= step && (!wcag || lo < 0.8)) { at.push(times[f]); dir = 1; hi = v; lo = v; continue; }
      if (dir !== -1 && hi - v >= step && (!wcag || v < 0.8)) { at.push(times[f]); dir = -1; lo = v; hi = v; continue; }
      if (dir === 1) hi = Math.max(hi, v); else if (dir === -1) lo = Math.min(lo, v); else { hi = Math.max(hi, v); lo = Math.min(lo, v); }
    }
    let best = 0;
    for (let a = 0, b = 0; a < at.length; a++) {
      while (b < at.length && at[b] - at[a] < 1000) b++;
      best = Math.max(best, Math.floor((b - a) / 2));
    }
    return [best, at.length / 2 / seconds];
  };
  const flashes = new Int32Array(n);
  const soft = new Int32Array(n);
  const rate = new Float32Array(n);
  const minY = new Float32Array(n);
  const maxY = new Float32Array(n);
  const ys: number[] = new Array(frames.length);
  const ls: number[] = new Array(frames.length);
  for (let c = 0; c < n; c++) {
    let mn = 1, mx = 0;
    for (let f = 0; f < frames.length; f++) { const y = frames[f][c]; ys[f] = y; ls[f] = L(y); mn = Math.min(mn, y); mx = Math.max(mx, y); }
    minY[c] = mn; maxY[c] = mx;
    if (frames.length < 2) continue;
    flashes[c] = worstSecond(ys, o.wcag, true)[0];
    [soft[c], rate[c]] = worstSecond(ls, o.soft, false);
  }
  const cc = cols >> 1, cr = rows >> 1, cn = cc * cr;
  const coarse = (fr: Float32Array, i: number) => { const x = (i % cc) * 2, y = ((i / cc) | 0) * 2; return (fr[y * cols + x] + fr[y * cols + x + 1] + fr[(y + 1) * cols + x] + fr[(y + 1) * cols + x + 1]) / 4; };
  let maxJumpShare = 0, maxJumpAtMs = 0, maxShiftShare = 0, maxShiftAtMs = 0, maxMeanStepL = 0;
  for (let f = 1; f < frames.length; f++) {
    let jumped = 0, shifted = 0, ma = 0, mb = 0;
    for (let c = 0; c < cn; c++) {
      const a = L(coarse(frames[f - 1], c)); const b = L(coarse(frames[f], c));
      const d = Math.abs(b - a);
      if (d >= o.jump) jumped++;
      if (d >= o.shift) shifted++;
      ma += a; mb += b;
    }
    if (jumped / cn > maxJumpShare) { maxJumpShare = jumped / cn; maxJumpAtMs = Math.round(times[f] - t0); }
    if (shifted / cn > maxShiftShare) { maxShiftShare = shifted / cn; maxShiftAtMs = Math.round(times[f] - t0); }
    maxMeanStepL = Math.max(maxMeanStepL, Math.abs(mb - ma) / cn);
  }
  // Regions: 8-connected cells that blink more than once a second.
  const seen = new Uint8Array(n);
  const blobs: FlashBlob[] = [];
  for (let c = 0; c < n; c++) {
    if (seen[c] || soft[c] < 2) continue;
    const stack = [c]; seen[c] = 1;
    let x0 = cols, y0 = rows, x1 = 0, y1 = 0, count = 0, worst = c;
    while (stack.length) {
      const i = stack.pop()!; const x = i % cols; const y = (i / cols) | 0;
      count++; x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y);
      if (soft[i] > soft[worst] || (soft[i] === soft[worst] && flashes[i] > flashes[worst])) worst = i;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        const nx = x + dx, ny = y + dy;
        if (nx < 0 || ny < 0 || nx >= cols || ny >= rows) continue;
        const j = ny * cols + nx;
        if (!seen[j] && soft[j] >= 2) { seen[j] = 1; stack.push(j); }
      }
    }
    blobs.push({ x: x0 * o.cellCss, y: y0 * o.cellCss, w: (x1 - x0 + 1) * o.cellCss, h: (y1 - y0 + 1) * o.cellCss, cells: count, flashes: flashes[worst], soft: soft[worst], rate: +rate[worst].toFixed(2), minY: +minY[worst].toFixed(3), maxY: +maxY[worst].toFixed(3) });
  }
  blobs.sort((a, b) => b.rate - a.rate || b.cells - a.cells);
  let maxF = 0, maxS = 0, maxR = 0, fc = 0, sc = 0;
  for (let c = 0; c < n; c++) { maxF = Math.max(maxF, flashes[c]); maxS = Math.max(maxS, soft[c]); maxR = Math.max(maxR, rate[c]); if (flashes[c] > 3) fc++; if (soft[c] > 3 || rate[c] > 3) sc++; }
  return {
    frames: frames.length, seconds: +seconds.toFixed(2), fps: +(frames.length / seconds).toFixed(1), cellCss: o.cellCss, cols, rows,
    maxFlashesPerS: maxF, maxSoftPerS: maxS, maxRatePerS: +maxR.toFixed(2), flashingCells: fc, softCells: sc,
    maxJumpShare: +maxJumpShare.toFixed(4), maxJumpAtMs, maxShiftShare: +maxShiftShare.toFixed(4), maxShiftAtMs, maxMeanStepL: +maxMeanStepL.toFixed(2), blobs: blobs.slice(0, 12),
  };
}
