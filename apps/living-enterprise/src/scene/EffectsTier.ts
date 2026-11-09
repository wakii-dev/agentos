/**
 * Pure rules for the post-FX tier and the tone-mapping operator (Effects.tsx renders them).
 * The operator was picked by blind comparison of Metal captures against the owner's 13:37 bar
 * (handoff living-enterprise-stage-6b-look-done.md). In DEV a capture script may try another one
 * via localStorage `le.fxTone` = agx | aces | neutral | linear (and `le.fxExposure`).
 */
import * as THREE from "three";
import type { Quality } from "@/engine/store";

export type FxTier = "full" | "lite" | "off" | "smooth";
export type ToneOperator = "agx" | "aces" | "neutral" | "linear";

const TONES: readonly ToneOperator[] = ["agx", "aces", "neutral", "linear"];

/** The shipped operator and exposure. */
export const DEFAULT_TONE: ToneOperator = "neutral";
export const DEFAULT_EXPOSURE = 1.28;
/** The shipped toe strength (see `filmToe`); 0 turns it off. */
export const DEFAULT_TOE = 0.06;

function devOverride(): { tone?: ToneOperator; exposure?: number; toe?: number } {
  if (!import.meta.env.DEV || typeof localStorage === "undefined") return {};
  const tone = localStorage.getItem("le.fxTone") as ToneOperator | null;
  const exposure = Number(localStorage.getItem("le.fxExposure"));
  const toe = localStorage.getItem("le.fxToe");
  return { tone: tone && TONES.includes(tone) ? tone : undefined, exposure: exposure > 0 ? exposure : undefined, toe: toe !== null && Number(toe) >= 0 ? Number(toe) : undefined };
}

const override = devOverride();
export const FX_TONE: ToneOperator = override.tone ?? DEFAULT_TONE;
export const FX_TONE_EXPOSURE: number = override.exposure ?? DEFAULT_EXPOSURE;
export const FX_TOE: number = override.toe ?? DEFAULT_TOE;

/**
 * A film toe on the tone-mapped image, in display (gamma) space: f(x) = (1 + t)Â·xÂ² / (x + t).
 * f(0) = 0 and f(1) = 1; values near black go deeper while the bright end is left almost as is, so
 * the shade side of a room gains depth without clipping the sunlit side. Neutral tone mapping keeps
 * the sunset's hues but has no toe of its own, which read as flat. Effects.tsx runs the same formula.
 */
export function filmToe(x: number, t = FX_TOE): number {
  return t <= 0 ? x : ((1 + t) * x * x) / (x + t);
}

/**
 * Post-FX are dropped first when the scene is degraded, on low quality, or when bloom is toggled off.
 * Smooth ("Mượt") is its own fixed tier whatever the bloom switch says: it never adapts.
 */
export function fxTier(o: { bloom: boolean; quality: Quality; degraded: boolean }): FxTier {
  if (o.quality === "smooth") return "smooth";
  if (!o.bloom || o.quality === "low" || o.degraded) return "off";
  return o.quality === "high" || o.quality === "auto" ? "full" : "lite";
}

/**
 * What each tier draws (Effects.tsx renders exactly this). Every tier, "off" included, renders the
 * scene through the composer into its frame buffer: a material's shader program depends on where the
 * scene is drawn (three compiles a material for the screen with the renderer's tone mapping and sRGB
 * output, for a render target with neither), so a tier that drew straight to the screen recompiled
 * every material in view when the tier changed (then the performance monitor's doing; since the crisp slice "auto"
 * settles once). On the GPU lane (Gate 6B) that
 * was 75 -> 127 programs and ~4 s of main-thread stalls in the middle of a handoff beat. "off" keeps
 * only the tone mapping, with SMAA for edges as full and lite have: 4x multisampling there cost 6 ms of
 * the default view's ~26 ms on the Intel UHD 630, SMAA ~2.8 ms (R3-1 perf handoff).
 */
export interface FxPipeline {
  /** The scene is drawn into the composer's frame buffer (never straight to the screen). */
  composer: boolean;
  multisampling: number;
  ao: boolean;
  bloom: boolean;
  vignette: boolean;
  smaa: boolean;
  /** One cheap full-screen edge pass instead of multisampling or SMAA's three passes (Smooth). */
  fxaa: boolean;
}

/**
 * Smooth draws the scene with no multisampling (4x MSAA was 6 ms of the default view's 26 ms on the
 * Intel UHD 630, R3-1 perf handoff) and smooths edges with FXAA, one pass at the render size.
 *
 * `split` ("Hai tương lai", R-26): the scene is drawn twice, each half by its own camera, so the passes
 * that read one camera's depth or spread light across the frame go: no AO, no bloom. Tone mapping, the toe,
 * the vignette and the tier's edge smoothing stay, so both halves keep the office's grade.
 */
export function fxPipeline(tier: FxTier, split = false): FxPipeline {
  const p = pipelineOf(tier);
  return split ? { ...p, ao: false, bloom: false } : p;
}

function pipelineOf(tier: FxTier): FxPipeline {
  if (tier === "smooth") return { composer: true, multisampling: 0, ao: false, bloom: false, vignette: true, smaa: false, fxaa: true };
  if (tier === "off") return { composer: true, multisampling: 0, ao: false, bloom: false, vignette: false, smaa: true, fxaa: false };
  return { composer: true, multisampling: 0, ao: tier === "full", bloom: true, vignette: true, smaa: true, fxaa: false };
}

/** The renderer state a scene material's program is compiled against for a pipeline (three's WebGLPrograms rule). */
export interface SceneOutput { target: "screen" | "frame-buffer"; toneMapping: THREE.ToneMapping; colorSpace: string }

/**
 * Where the scene's materials are drawn under `p` and what three folds into their programs: drawn to
 * the screen, the renderer's tone mapping (`screenTone`) and its sRGB output; into a render target,
 * neither (the composer's ToneMapping pass applies the operator after). The composer forces the
 * renderer's own tone mapping to NoToneMapping while mounted.
 */
export function sceneOutput(p: { composer: boolean }, screenTone: THREE.ToneMapping): SceneOutput {
  return p.composer
    ? { target: "frame-buffer", toneMapping: THREE.NoToneMapping, colorSpace: THREE.LinearSRGBColorSpace }
    : { target: "screen", toneMapping: screenTone, colorSpace: THREE.SRGBColorSpace };
}

/** The renderer-side operator matching `tone`, for a path without a composer (none ships; kept for captures and tests). */
export function rendererToneMapping(tone: ToneOperator): THREE.ToneMapping {
  switch (tone) {
    case "agx": return THREE.AgXToneMapping;
    case "aces": return THREE.ACESFilmicToneMapping;
    case "neutral": return THREE.NeutralToneMapping;
    default: return THREE.LinearToneMapping;
  }
}
