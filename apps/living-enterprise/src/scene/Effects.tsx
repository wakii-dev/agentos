/**
 * Post-processing, by tier (`fxTier`):
 * - full (auto/high): N8AO contact shadows at HALF resolution, bloom that only catches what glows
 *   (screens, LEDs, emblems, lit signs: luminance threshold above any lit wall), tone mapping, a
 *   light vignette, SMAA.
 * - lite (balanced): the same without N8AO.
 * - smooth ("Mượt", fixed, never adapts): tone mapping, toe and vignette, FXAA for edges; no AO, bloom or MSAA.
 * - off (low, bloom toggled off, or "auto" settled on the cheaper path, adaptiveQuality.settle): the composer
 *   with tone mapping only and SMAA for edges (no multisampling: 6 ms on an iGPU). Still the composer, never straight to
 *   the screen: a tier change must not recompile the scene's materials (EffectsTier.fxPipeline).
 * Every tier ends in the same grade: neutral tone mapping, then a film toe (EffectsTier.filmToe).
 * The composer forces the renderer to NoToneMapping, so the operator is explicit (`FX_TONE`).
 */
import { useCallback, useEffect } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import { Bloom, EffectComposer, FXAA, N8AO, SMAA, ToneMapping, Vignette, wrapEffect } from "@react-three/postprocessing";
import { Effect, ToneMappingMode } from "postprocessing";
import { useStore } from "@/engine/store";
import { FX_TOE, FX_TONE, FX_TONE_EXPOSURE, fxPipeline, fxTier, type FxTier, type ToneOperator } from "./EffectsTier";
import { splitRenderPass } from "./parallel/splitView";
import { fixHalfResTargets, type AOPass } from "./aoHalfRes";

/** EffectsTier.filmToe on the GPU, in display space; merged into the same full-screen pass as the tone mapping. */
class FilmToeEffect extends Effect {
  constructor({ toe = FX_TOE }: { toe?: number } = {}) {
    super("FilmToeEffect", /* glsl */ `
      uniform float toe;
      void mainImage(const in vec4 inputColor, const in vec2 uv, out vec4 outputColor) {
        vec3 x = pow(clamp(inputColor.rgb, 0.0, 1.0), vec3(1.0 / 2.2));
        x = (1.0 + toe) * x * x / (x + toe);
        outputColor = vec4(pow(x, vec3(2.2)), inputColor.a);
      }`, { uniforms: new Map([["toe", new THREE.Uniform(toe)]]) });
  }
}
const FilmToe = wrapEffect(FilmToeEffect);

declare global {
  interface Window {
    /** Dev-only: the post-FX tier in use, the tone-mapping operator and its toe, and whether AO runs at half resolution, for the look e2e. */
    __livingEnterpriseFx?: { tier: FxTier; tone: string; toe: number; aoHalfRes?: boolean };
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
  const split = useStore((s) => s.split);
  const gl = useThree((s) => s.gl);
  const tier = fxTier({ bloom, quality, degraded });
  const fx = fxPipeline(tier, split);
  const aoRef = useCallback((pass: AOPass | null) => fixHalfResTargets(pass), []);

  // One operator and exposure on every tier: the composer's ToneMapping pass reads the renderer's exposure.
  // The renderer's own tone mapping stays as the composer sets it (NoToneMapping) on every tier, so a tier
  // change never changes a scene material's program (EffectsTier.fxPipeline).
  useEffect(() => {
    gl.toneMappingExposure = FX_TONE_EXPOSURE;
    if (import.meta.env.DEV) window.__livingEnterpriseFx = { tier, tone: FX_TONE, toe: FX_TOE, aoHalfRes: tier === "full" };
  }, [gl, tier]);

  return (
    // The render pass is "Hai tương lai"'s (parallel/splitView.ts): RenderPass itself unless the split is on,
    // then one scissored pass per half into the same frame buffer, so the grade below applies to both.
    <EffectComposer multisampling={fx.multisampling} renderPass={splitRenderPass}>
      {fx.ao && <N8AO ref={aoRef} halfRes depthAwareUpsampling quality="performance" aoRadius={1.1} intensity={2.4} distanceFalloff={1.2} color="#05060d" />}
      {fx.bloom && <Bloom luminanceThreshold={1.2} luminanceSmoothing={0.15} intensity={0.38} mipmapBlur radius={0.55} />}
      <ToneMapping mode={TONE_MODE[FX_TONE]} />
      {FX_TOE > 0 && <FilmToe toe={FX_TOE} />}
      {fx.vignette && <Vignette eskil={false} offset={0.35} darkness={0.36} />}
      {fx.smaa && <SMAA />}
      {fx.fxaa && <FXAA />}
    </EffectComposer>
  );
}
