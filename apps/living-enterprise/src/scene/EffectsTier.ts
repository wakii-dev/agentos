/**
 * Pure rules for the post-FX tier and the tone-mapping operator (Effects.tsx renders them).
 * The operator was picked by blind comparison of Metal captures against the owner's 13:37 bar
 * (handoff living-enterprise-stage-6b-look-done.md). In DEV a capture script may try another one
 * via localStorage `le.fxTone` = agx | aces | neutral | linear (and `le.fxExposure`).
 */
import * as THREE from "three";
import type { Quality } from "@/engine/store";

export type FxTier = "full" | "lite" | "off";
export type ToneOperator = "agx" | "aces" | "neutral" | "linear";

const TONES: readonly ToneOperator[] = ["agx", "aces", "neutral", "linear"];

/** The shipped operator and exposure. */
export const DEFAULT_TONE: ToneOperator = "neutral";
export const DEFAULT_EXPOSURE = 1.12;

function devOverride(): { tone?: ToneOperator; exposure?: number } {
  if (!import.meta.env.DEV || typeof localStorage === "undefined") return {};
  const tone = localStorage.getItem("le.fxTone") as ToneOperator | null;
  const exposure = Number(localStorage.getItem("le.fxExposure"));
  return { tone: tone && TONES.includes(tone) ? tone : undefined, exposure: exposure > 0 ? exposure : undefined };
}

const override = devOverride();
export const FX_TONE: ToneOperator = override.tone ?? DEFAULT_TONE;
export const FX_TONE_EXPOSURE: number = override.exposure ?? DEFAULT_EXPOSURE;

/** Post-FX are dropped first when the scene is degraded, on low quality, or when bloom is toggled off. */
export function fxTier(o: { bloom: boolean; quality: Quality; degraded: boolean }): FxTier {
  if (!o.bloom || o.quality === "low" || o.degraded) return "off";
  return o.quality === "high" || o.quality === "auto" ? "full" : "lite";
}

/** The renderer-side operator matching `tone`, for the tier without a composer. */
export function rendererToneMapping(tone: ToneOperator): THREE.ToneMapping {
  switch (tone) {
    case "agx": return THREE.AgXToneMapping;
    case "aces": return THREE.ACESFilmicToneMapping;
    case "neutral": return THREE.NeutralToneMapping;
    default: return THREE.LinearToneMapping;
  }
}
