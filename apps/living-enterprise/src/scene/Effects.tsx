/**
 * Post-processing, by tier (`fxTier`):
 * - full (auto/high): N8AO contact shadows, bloom that only catches what glows (screens, LEDs,
 *   emblems, lit signs: luminance threshold above any lit wall), tone mapping, a soft vignette, SMAA.
 * - lite (balanced): the same without N8AO.
 * - off (low, bloom toggled off, or the performance monitor has degraded the scene): no composer;
 *   the renderer's own tone mapping is set to the same operator so the tiers match in colour.
 * The composer forces the renderer to NoToneMapping, so without a ToneMapping effect the full tier
 * had none at all; the operator is now explicit (`FX_TONE`). The degraded tier drops post-FX first.
 */
import { useEffect } from "react";
import { useThree } from "@react-three/fiber";
import { Bloom, EffectComposer, N8AO, SMAA, ToneMapping, Vignette } from "@react-three/postprocessing";
import { ToneMappingMode } from "postprocessing";
import { useStore } from "@/engine/store";
import { FX_TONE, FX_TONE_EXPOSURE, fxTier, rendererToneMapping, type FxTier, type ToneOperator } from "./EffectsTier";

declare global {
  interface Window {
    /** Dev-only: the post-FX tier in use and the tone-mapping operator, for the look e2e. */
    __livingEnterpriseFx?: { tier: FxTier; tone: string };
  }
}

const TONE_MODE: Record<ToneOperator, ToneMappingMode> = {
  agx: ToneMappingMode.AGX,
  aces: ToneMappingMode.ACES_FILMIC,
  neutral: ToneMappingMode.NEUTRAL,
  linear: ToneMappingMode.LINEAR,
};

export function Effects({ degraded }: { degraded: boolean }) {
  const bloom = useStore((s) => s.bloom);
  const quality = useStore((s) => s.quality);
  const gl = useThree((s) => s.gl);
  const tier = fxTier({ bloom, quality, degraded });

  // One operator and exposure on every tier: the composer's ToneMapping pass reads the renderer's exposure.
  useEffect(() => {
    gl.toneMappingExposure = FX_TONE_EXPOSURE;
    if (tier === "off") gl.toneMapping = rendererToneMapping(FX_TONE);
    if (import.meta.env.DEV) window.__livingEnterpriseFx = { tier, tone: FX_TONE };
  }, [gl, tier]);

  if (tier === "off") return null;
  return (
    <EffectComposer multisampling={0}>
      {/* halfRes is off on purpose: n8ao 2.0.1's half-res MRT target breaks three ≥ 0.17x (texture getter returns an array). */}
      {tier === "full" && <N8AO halfRes={false} quality="performance" aoRadius={1.1} intensity={2.6} distanceFalloff={1.2} color="#040611" />}
      <Bloom luminanceThreshold={1.2} luminanceSmoothing={0.15} intensity={0.42} mipmapBlur radius={0.6} />
      <ToneMapping mode={TONE_MODE[FX_TONE]} />
      <Vignette eskil={false} offset={0.3} darkness={0.5} />
      <SMAA />
    </EffectComposer>
  );
}

