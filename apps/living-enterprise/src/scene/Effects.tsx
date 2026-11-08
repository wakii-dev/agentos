/**
 * Post-processing, by tier (`fxTier`):
 * - full (auto/high): N8AO contact shadows at HALF resolution, bloom that only catches what glows
 *   (screens, LEDs, emblems, lit signs: luminance threshold above any lit wall), tone mapping, a
 *   light vignette, SMAA.
 * - lite (balanced): the same without N8AO.
 * - smooth ("Mượt", fixed, never adapts): tone mapping, toe and vignette, FXAA for edges; no AO, bloom or MSAA.
 * - off (low, bloom toggled off, or the performance monitor has degraded the scene): the composer
 *   with tone mapping only and SMAA for edges (no multisampling: 6 ms on an iGPU). Still the composer, never straight to
 *   the screen: a tier change must not recompile the scene's materials (EffectsTier.fxPipeline).
 * Every tier ends in the same grade: neutral tone mapping, then a film toe (EffectsTier.filmToe).
 * The composer forces the renderer to NoToneMapping, so the operator is explicit (`FX_TONE`).
 */
import { useCallback, useEffect } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import { Bloom, EffectComposer, FXAA, N8AO, SMAA, ToneMapping, Vignette, wrapEffect, type N8AOProps } from "@react-three/postprocessing";
import { Effect, ToneMappingMode } from "postprocessing";
import { useStore } from "@/engine/store";
import { FX_TOE, FX_TONE, FX_TONE_EXPOSURE, fxPipeline, fxTier, type FxTier, type ToneOperator } from "./EffectsTier";
import { splitRenderPass } from "./parallel/splitView";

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

type AOPass = NonNullable<Extract<N8AOProps["ref"], { current: unknown }>["current"]>;
interface HalfResTargets { configureHalfResTargets(): void; depthDownsampleTarget: THREE.WebGLRenderTarget | null; setSize(w: number, h: number): void; width: number; height: number }

const patched = new WeakSet<object>();

/**
 * n8ao 2.0.1 builds its half-resolution depth+normal target as a render target whose `texture`
 * getter returns the ARRAY of textures. three ≥ 0.17x reads `renderTarget.texture` as one texture,
 * so that target never binds and half-res AO broke the frame. Same target, built the current way
 * (`count: 2`; `textures[0]` depth as float red, `textures[1]` normals as half-float RGBA).
 */
function fixHalfResTargets(pass: AOPass | null): void {
  if (!pass || patched.has(pass)) return;
  patched.add(pass);
  const p = pass as unknown as HalfResTargets;
  const original = p.configureHalfResTargets.bind(p);
  p.configureHalfResTargets = () => {
    original();
    const old = p.depthDownsampleTarget;
    if (!old) return;
    const t = new THREE.WebGLRenderTarget(Math.max(1, Math.floor(p.width / 2)), Math.max(1, Math.floor(p.height / 2)), { count: 2, depthBuffer: false, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
    t.textures[0].format = THREE.RedFormat;
    t.textures[0].type = THREE.FloatType;
    t.textures[1].format = THREE.RGBAFormat;
    t.textures[1].type = THREE.HalfFloatType;
    old.dispose();
    p.depthDownsampleTarget = t;
  };
  // Already configured half-res before the patch: rebuild once.
  if (p.depthDownsampleTarget) { p.configureHalfResTargets(); p.setSize(p.width, p.height); }
}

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
