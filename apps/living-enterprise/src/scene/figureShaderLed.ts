/**
 * A digital worker's LEDs (owner design sheet 2026-11-08), in four places only: a short strip on the collar, thin
 * lines over the shoulders and down the arms, the "DW//" logo on the chest and one vertical line down the back.
 * Their colour is the worker's status, from ui/labels.ts `LED_STATE_HEX`, and nothing else: the kind never tints
 * them (it is on the shoulder icon and the badge, figureProfileRole.ts). People wear no LED.
 *
 * Three intensities, all soft and readable across the floor, never a blink:
 *   steady    a soft, even glow: online and ready (idle, completed), dimmer at rest (offline)
 *   running   while processing (working, collaborating): a light runs slowly along each line, the arm lines at full
 *   pulse     when someone has to step in (waiting for approval, failed): the glow swells and settles once every
 *             PULSE_S seconds on a cosine (WCAG 2.3.1: far under three flashes a second)
 * The shoulder and arm lines are always lit, softly (ARM_REST) when not processing. Reduced motion holds each one still
 * at its own level. The brightest LED stays under the bloom threshold (1.2), so a
 * figure never blooms into a blob. The pattern is computed in the shader from per-figure uniforms (colour, mode,
 * level, arms, phase) and one clock shared by every figure: nothing per frame but a few numbers.
 */
import * as THREE from "three";
import type { WorkerState } from "@/domain/types";
import { LED_STATE_HEX, type LedStatus } from "@/ui/labels";

export type LedMode = "steady" | "running" | "pulse";

const LED_MODE: Record<LedStatus, LedMode> = {
  online: "steady", processing: "running", approval: "pulse", error: "pulse", updating: "running", resting: "steady",
};
/** Each status's base brightness (share of LED_PEAK). */
const LED_LEVEL: Record<LedStatus, number> = {
  online: 0.75, processing: 0.72, approval: 0.92, error: 0.92, updating: 0.72, resting: 0.5,
};
/**
 * The shoulder and arm lines' share of the level when the worker is not processing: always softly lit in the status
 * colour (an unlit line read as a dark seam, review 2026-11-08), full while the light runs along them.
 */
export const ARM_REST = 0.7;
/**
 * The LEDs' radiance at full brightness: the colour's brightest channel (linear). A colour is scaled by its brightest
 * channel, not to one luminance: scaled to the luminance of the others, a red or a blue went far over 1 in one channel
 * and the tone mapping washed it to pink or white. At 1 its luminance is at most 1, under the bloom threshold (1.2).
 */
export const LED_PEAK = 1;
/** One swell of the pulse, seconds: slow, about one and a half seconds. */
export const PULSE_S = 1.6;
/** The pulse never goes out: from this share of its level up to all of it (final-look: 0.42 → 0.55, the amber and the red read weak at mid range in the trough). */
export const PULSE_FLOOR = 0.55;
/** The running light: one pass along the lines every RUN_S seconds, a soft head RUN_TAIL_M long either side. */
export const RUN_S = 2.6;
export const RUN_TAIL_M = 0.13;
/** How far the light runs from the collar (metres): the length of an arm line. */
export const RUN_LEN_M = 0.62;
/** The light's floor and peak while running, as a share of the level; held still (reduced motion) at RUN_STILL. */
export const RUN_FLOOR = 0.5;
export const RUN_STILL = 0.8;

/**
 * Far off, a line in a compact place (collar, back) stays at least LED_MIN_PX screen pixels wide (it widens with distance, in screen space) up to the
 * cap its own part of the uniform allows, and the lines glow up to LED_FAR_BOOST brighter (still at most LED_PEAK in the
 * brightest channel): a line a pixel wide is averaged with the jacket round it and reads far dimmer than it is. In that
 * range the running light swings less (LED_FAR_CALM), so a patch a few pixels across never twinkles; the pulse keeps its
 * full, slow swell, since it is the call to step in.
 * "Far" ramps in between LED_FAR_FROM and LED_FAR_TO metres per CSS pixel (about 2.5 and 12 m away at 1440×900).
 * final-look review (yellow and red weak at mid, blue washed out on the pale jacket far off): 3.5 → 5 px.
 * final-fix review ("thick enough to paint whole arms at mid range"): the 5 px hold only far off; near by and at mid range
 * the floor is LED_MIN_NEAR_PX, ramping up with `ledFar`, so a line keeps its own few millimetres until it would thin
 * under a pixel and a half: a thin, elegant strip close up, a readable line across the floor.
 */
export const LED_MIN_PX = 5;
export const LED_MIN_NEAR_PX = 1.6;
export const LED_FAR_FROM = 0.0025;
export const LED_FAR_TO = 0.012;
export const LED_FAR_BOOST = 0.5;
export const LED_FAR_CALM = 0.6;
/**
 * A colour of low luminance (the processing blue, the error red) is lifted towards LED_FAR_MIN_LUM, by at most
 * LED_FAR_LIFT far off and LED_NEAR_LIFT_SHARE of that near by: on the silver jacket a blue at the brightest a blue gets
 * in one channel read as the jacket's own cool shade, as piping rather than light. The lift keeps the hue and stays far
 * under the bloom threshold. final-look: 0.5 → 0.4, since a dark channel now frames every line (LED_SURROUND_*): lifted
 * further, the blue went pale on the pale jacket.
 */
export const LED_FAR_MIN_LUM = 0.4;
export const LED_FAR_LIFT = 2.2;
export const LED_NEAR_LIFT_SHARE = 0.6;
/**
 * A lit line looks like light, not print: its core goes LED_CORE_WHITE of the way to white (at the same brightest
 * channel, so never brighter than LED_PEAK) and it spills LED_HALO_SHARE of its light on the cloth either side, over
 * LED_HALO_M. The spill is painted, not bloomed: the bloom threshold is never reached.
 */
export const LED_CORE_WHITE = 0.12;
export const LED_HALO_SHARE = 0.4;
export const LED_HALO_M = 0.007;
/**
 * Every line runs in a dark channel wider than itself (final-look review: on the pale silver jacket the yellow and the
 * red read weak at mid range and the blue washed out far off; a lit line needs a dark ground round it): LED_SURROUND_M
 * each side near by, LED_SURROUND_PX screen pixels each side far off, the cloth darkened to LED_SURROUND_DARK of the
 * channel's own shade. Near by it reads as the graphite piping a light strip is set in. Far off, the spill and the
 * whiter core give way to the plain status colour (LED_FAR_CORE, LED_FAR_HALO), which keeps it saturated.
 */
export const LED_SURROUND_M = 0.0025;
export const LED_SURROUND_PX = 1.5;
export const LED_SURROUND_DARK = 0.9;
export const LED_FAR_CORE = 0.25;
export const LED_FAR_HALO = 0.4;
/**
 * The shoulder and arm lines are FINE lines at every range (independent review, r3-2: at the default camera the far floor
 * above, about 8 px with its channel, was as wide as an arm of about 6 to 8 px, and painted whole sleeves; two rounds of
 * tuning that floor traded readability against the fill). They no longer take part in far-range recognition: that is the
 * compact places' work (collar, chest logo, back; figureShaderDw.ts). A fine line holds about a pixel (LED_FINE_MIN_PX) up to
 * LED_FINE_CAP_M either side, 16 mm of a 90 mm sleeve; its channel and spill stay their own few millimetres and never widen
 * in screen space. Under a pixel it is box-filtered (`ledFine`): dimmer, never snapping on and off as a figure moves.
 */
export const LED_FINE_MIN_PX = 1.1;
export const LED_FINE_CAP_M = 0.008;

/**
 * PURE: the brightest a lit line gets anywhere (linear radiance) for a colour at a level, as the shader draws it: far
 * off (lifted and boosted) in its core. Under the bloom threshold in luminance.
 */
export function ledPeakRadiance(hex: string, level: number): THREE.Color {
  const c = ledRadiance(hex, LED_PEAK);
  const lum = 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b;
  c.multiplyScalar(Math.min(Math.max(LED_FAR_MIN_LUM / Math.max(lum, 1e-3), 1), LED_FAR_LIFT));
  const peak = Math.max(c.r, c.g, c.b);
  return c.lerp(new THREE.Color(peak, peak, peak), LED_CORE_WHITE * LED_FAR_CORE).multiplyScalar(Math.min(level * (1 + LED_FAR_BOOST), 1));
}

export interface LedLook {
  status: LedStatus; hex: string; mode: LedMode; level: number;
  /** The shoulder and arm lines' share of the level: 1 while processing (the light runs along them), ARM_REST otherwise. */
  arms: number;
}

/** PURE and total over WorkerState: what a digital worker's LEDs show in a state. */
export function ledOf(state: WorkerState): LedLook {
  const { status, hex } = LED_STATE_HEX[state];
  const mode = LED_MODE[status];
  return { status, hex, mode, level: LED_LEVEL[status], arms: mode === "running" ? 1 : ARM_REST };
}

/** PURE: 0 near … 1 far, by metres per screen pixel; the same curve the shader draws. */
export function ledFar(mPerPx: number): number {
  const u = Math.min(1, Math.max(0, (mPerPx - LED_FAR_FROM) / (LED_FAR_TO - LED_FAR_FROM)));
  return u * u * (3 - 2 * u);
}

/** PURE: the fewest screen pixels a line is drawn wide at `mPerPx`: LED_MIN_NEAR_PX near by, LED_MIN_PX far off. */
export function ledMinPx(mPerPx: number): number {
  return LED_MIN_NEAR_PX + (LED_MIN_PX - LED_MIN_NEAR_PX) * ledFar(mPerPx);
}

/** PURE: a line's half-width (m) for its own half-width `hw`, the screen pixel `mPerPx` and its part's `cap`; the shader's `ledWidth`. */
export function ledHalfWidth(hw: number, mPerPx: number, cap: number): number {
  return Math.min(Math.max(hw, mPerPx * ledMinPx(mPerPx) * 0.5), cap);
}

/** PURE: a fine line's half-width (m) for its own half-width `hw` and the screen pixel `mPerPx`; the shader's `ledFineWidth`. */
export function ledFineHalfWidth(hw: number, mPerPx: number): number {
  return Math.min(Math.max(hw, mPerPx * LED_FINE_MIN_PX * 0.5), LED_FINE_CAP_M);
}

/** PURE: the pulse's share of its level at `seconds` (0..1), the same curve the shader draws. */
export function pulseAt(seconds: number): number {
  return PULSE_FLOOR + (1 - PULSE_FLOOR) * (0.5 - 0.5 * Math.cos((2 * Math.PI * seconds) / PULSE_S));
}

/** PURE: the running light's share of its level at `s` metres along a line, at `seconds` and `far` (ledFar), the same curve the shader draws. */
export function runAt(s: number, seconds: number, far = 0): number {
  const head = (((seconds / RUN_S) % 1) + 1) % 1 * (RUN_LEN_M + 2 * RUN_TAIL_M) - RUN_TAIL_M;
  const d = (s - head) / RUN_TAIL_M;
  const floor = RUN_FLOOR + (1 - (1 - RUN_FLOOR) * (1 - LED_FAR_CALM) - RUN_FLOOR) * far;
  return floor + (1 - floor) * Math.exp(-d * d);
}

/**
 * Shared by every figure: the LED clock (seconds, held still with reduced motion), motion on/off, the role icons
 * on/off (display.emblems), and the size of a screen pixel (`uPxScale`: metres per pixel = x × depth + y, from the
 * camera; a line widens by it far away). The pixel comes from the camera and not from the surface's own derivative:
 * at a grazing angle that derivative is large, and a line widened by it ran along every silhouette like a rim light.
 */
export const LED_SHARED = {
  uLedClock: { value: 0 }, uLedMotion: { value: 1 }, uKindIcon: { value: 1 }, uPxScale: { value: new THREE.Vector2(0.0009, 0) },
  /** Drawn pixels per CSS pixel: line widths and the far range are in CSS pixels, the size a viewer sees, whatever the screen. */
  uLedDpr: { value: 1 },
};

export interface LedFrame {
  seconds: number; reducedMotion: boolean; icons: boolean;
  /** Metres per drawn pixel at depth 1 (perspective), and flat (orthographic). */
  pxPerDepth: number; pxFlat: number;
  /** Drawn pixels per CSS pixel (the renderer's pixel ratio); the screen's when not given. */
  dpr?: number;
}

/** Once a frame (any figure may call it; it only copies a few numbers). */
export function tickLeds(f: LedFrame): void {
  LED_SHARED.uLedClock.value = f.reducedMotion ? 0 : f.seconds;
  LED_SHARED.uLedMotion.value = f.reducedMotion ? 0 : 1;
  LED_SHARED.uKindIcon.value = f.icons ? 1 : 0;
  LED_SHARED.uPxScale.value.set(f.pxPerDepth, f.pxFlat);
  const dpr = f.dpr ?? (typeof window === "undefined" ? 1 : window.devicePixelRatio);
  LED_SHARED.uLedDpr.value = Math.min(4, Math.max(0.5, Number.isFinite(dpr) ? dpr : 1));
}

/** Metres per drawn pixel of a camera, at depth 1 (perspective) or anywhere (orthographic), for `tickLeds`. */
export function cameraPixel(camera: THREE.Camera, bufferH: number): { pxPerDepth: number; pxFlat: number } {
  const p = camera as THREE.PerspectiveCamera;
  if (p.isPerspectiveCamera) return { pxPerDepth: (2 * Math.tan(THREE.MathUtils.degToRad(p.fov) / 2)) / Math.max(1, bufferH), pxFlat: 0 };
  const o = camera as THREE.OrthographicCamera;
  return { pxPerDepth: 0, pxFlat: (o.top - o.bottom) / (o.zoom || 1) / Math.max(1, bufferH) };
}

/** A figure's own LED uniforms: its colour (linear, at LED_PEAK) and x mode (0 steady, 1 running, 2 pulse), y level, z arms, w phase (s). */
export interface LedUniforms { uLedColor: { value: THREE.Color }; uLed: { value: THREE.Vector4 } }

export function ledUniforms(): LedUniforms {
  return { uLedColor: { value: new THREE.Color(0, 0, 0) }, uLed: { value: new THREE.Vector4(0, 0, 0, 0) } };
}

const MODE_INDEX: Record<LedMode, number> = { steady: 0, running: 1, pulse: 2 };
const _c = new THREE.Color();

/** An LED colour (linear) with its brightest channel at `peak`: the same hue, as bright as a light of that colour gets. */
export function ledRadiance(hex: string, peak: number, out = new THREE.Color()): THREE.Color {
  const c = out.set(hex);
  return c.multiplyScalar(peak / Math.max(c.r, c.g, c.b, 1e-3));
}

/** Write a look into a figure's LED uniforms (null: no LED, a person). `phase`: the figure's own offset, so nobody pulses in unison. */
export function setLed(u: LedUniforms, look: LedLook | null, phase: number): void {
  if (!look) { u.uLedColor.value.setRGB(0, 0, 0); u.uLed.value.set(0, 0, 0, 0); return; }
  u.uLedColor.value.copy(ledRadiance(look.hex, LED_PEAK, _c));
  u.uLed.value.set(MODE_INDEX[look.mode], look.level, look.arms, phase);
}

/**
 * The LED's brightness, shared by the rigged and the procedural figure. `screenPx(depth)`: metres per CSS pixel there.
 * `ledFar(px)`: 0 near … 1 far. `ledGain(s, far)`: the share of the level at `s` metres along a line from where its
 * light starts (the running light calmer far off); `ledGlow()`: the same without the running light (the logo).
 * `ledBright(light, far)`: the far boost, never past LED_PEAK. `ledWidth(hw, px, cap)`: a line's half-width, at least
 * `ledMinPx` pixels wide (LED_MIN_NEAR_PX near by, LED_MIN_PX far off). `ledFine*`: the same for a fine line (LED_FINE_*),
 * which never widens past its cap and whose channel and spill never widen at all.
 */
export const LED_GLSL = /* glsl */ `
uniform vec3 uLedColor;
uniform vec4 uLed;
uniform float uLedClock, uLedMotion, uLedDpr;
uniform vec2 uPxScale;
/** Metres per CSS pixel at a view depth (the camera's, not the surface's). */
float screenPx(float depth) { return (uPxScale.x * depth + uPxScale.y) * uLedDpr; }
float ledFar(float px) { return smoothstep(${LED_FAR_FROM.toFixed(4)}, ${LED_FAR_TO.toFixed(4)}, px); }
float ledPulse() {
  float c = 0.5 - 0.5 * cos(6.2831853 * (uLedClock + uLed.w) / ${PULSE_S.toFixed(3)});
  return mix(1.0, ${PULSE_FLOOR.toFixed(3)} + ${(1 - PULSE_FLOOR).toFixed(3)} * c, uLedMotion);
}
float ledRun(float s, float far) {
  float head = fract((uLedClock + uLed.w) / ${RUN_S.toFixed(3)}) * ${(RUN_LEN_M + 2 * RUN_TAIL_M).toFixed(3)} - ${RUN_TAIL_M.toFixed(3)};
  float d = (s - head) / ${RUN_TAIL_M.toFixed(3)};
  float floorShare = mix(${RUN_FLOOR.toFixed(3)}, 1.0 - ${(1 - RUN_FLOOR).toFixed(3)} * (1.0 - ${LED_FAR_CALM.toFixed(3)}), far);
  return mix(${RUN_STILL.toFixed(3)}, floorShare + (1.0 - floorShare) * exp(-d * d), uLedMotion);
}
float ledGain(float s, float far) { return uLed.x > 1.5 ? ledPulse() : uLed.x > 0.5 ? ledRun(s, far) : 1.0; }
float ledGlow() { return uLed.x > 1.5 ? ledPulse() : uLed.x > 0.5 ? ${RUN_STILL.toFixed(3)} : 1.0; }
float ledBright(float light, float far) { return min(light * (1.0 + ${LED_FAR_BOOST.toFixed(3)} * far), 1.0); }
/** The far lift of a dim hue's colour (see LED_FAR_MIN_LUM). */
vec3 ledFarColor(float far) {
  float lum = dot(uLedColor, vec3(0.2126, 0.7152, 0.0722));
  return uLedColor * mix(1.0, clamp(${LED_FAR_MIN_LUM.toFixed(3)} / max(lum, 1e-3), 1.0, ${LED_FAR_LIFT.toFixed(3)}), mix(${LED_NEAR_LIFT_SHARE.toFixed(3)}, 1.0, far));
}
float ledWidth(float hw, float px, float cap) {
  float minPx = mix(${LED_MIN_NEAR_PX.toFixed(3)}, ${LED_MIN_PX.toFixed(3)}, ledFar(px));
  return min(max(hw, px * minPx * 0.5), cap);
}
/**
 * Coverage of a line of half-width hw at distance d: widened by the screen pixel px far away, up to cap, and
 * antialiased over d's own change across the pixel (soft at a grazing angle, never wider; capped, so a jump in d at a
 * seam is not a line).
 */
float ledLine(float d, float hw, float px, float cap) {
  float w = ledWidth(hw, px, cap);
  float a = clamp(fwidth(d) * 0.75, 1e-5, w);
  return 1.0 - smoothstep(w - a, w + a, abs(d));
}
/** The light's spill on the cloth either side of a line (0..1), LED_HALO_M wide near by and a pixel and a half far off. */
float ledHalo(float d, float hw, float px, float cap) {
  float w = ledWidth(hw, px, cap);
  float h = max(${LED_HALO_M.toFixed(4)}, px * 1.5);
  float o = max(abs(d) - w, 0.0) / h;
  return exp(-o * o) * smoothstep(w * 0.5, w * 1.05, abs(d));
}
/** The dark channel round a line (0..1): from its edge out LED_SURROUND_M near by, LED_SURROUND_PX pixels far off. */
float ledSurround(float d, float hw, float px, float cap) {
  float w = ledWidth(hw, px, cap);
  float s = max(${LED_SURROUND_M.toFixed(4)}, px * ${LED_SURROUND_PX.toFixed(2)});
  float a = clamp(fwidth(d) * 0.75, 1e-5, s);
  return 1.0 - smoothstep(w + s - a, w + s + a, abs(d));
}
float ledFineWidth(float hw, float px) { return min(max(hw, px * ${(LED_FINE_MIN_PX * 0.5).toFixed(3)}), ${LED_FINE_CAP_M.toFixed(4)}); }
/** The share of this pixel a band of half-width w covers (a box filter over d's change across the pixel): it fades under a pixel, it cannot twinkle. */
float ledBand(float d, float w) {
  float a = max(fwidth(d) * 0.5, 1e-5);
  return clamp(min(d + a, w) - max(d - a, -w), 0.0, 2.0 * a) / (2.0 * a);
}
float ledFine(float d, float hw, float px) { return ledBand(d, ledFineWidth(hw, px)); }
float ledFineSurround(float d, float hw, float px) { return ledBand(d, ledFineWidth(hw, px) + ${LED_SURROUND_M.toFixed(4)}); }
/** The spill either side of a fine line: its own few millimetres, gone far off (spread over pixels it tinted the whole sleeve). */
float ledFineHalo(float d, float hw, float px, float far) {
  float w = ledFineWidth(hw, px);
  float o = max(abs(d) - w, 0.0) / ${LED_HALO_M.toFixed(4)};
  return exp(-o * o) * smoothstep(w * 0.5, w * 1.05, abs(d)) * (1.0 - far);
}
float ledFineCore(float d, float hw, float px) { return 1.0 - smoothstep(0.0, ledFineWidth(hw, px) * 0.55, abs(d)); }
/** The line's hot core (0..1): its middle reads whiter, as a lit diode does. */
float ledCore(float d, float hw, float px, float cap) {
  return 1.0 - smoothstep(0.0, ledWidth(hw, px, cap) * 0.55, abs(d));
}
/**
 * A lit line's light: the status colour, whiter in its core, and its spill on the cloth round it. The core keeps the
 * brightest channel where it is (never past LED_PEAK) and the spill is a fraction of the line's own.
 */
vec3 ledLight(float body, float core, float halo, float far) {
  vec3 col = ledFarColor(far);
  float peak = max(max(col.r, col.g), col.b);
  vec3 hot = mix(col, vec3(peak), ${LED_CORE_WHITE.toFixed(3)} * core * mix(1.0, ${LED_FAR_CORE.toFixed(3)}, far));
  return hot * ledBright(body, far) + col * min(halo * ${LED_HALO_SHARE.toFixed(3)}, ${LED_HALO_SHARE.toFixed(3)}) * mix(1.0, ${LED_FAR_HALO.toFixed(3)}, far);
}
`;
