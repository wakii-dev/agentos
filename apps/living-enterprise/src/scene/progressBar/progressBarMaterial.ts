/**
 * The progress bars' one material and geometry (progressBar.ts, ProgressBars.tsx): a camera-facing quad per bar,
 * instanced, shaded as a rounded capsule with a dark track and the processing LED colour filling it.
 *
 * Per instance:
 *   instanceMatrix   the bar's centre (translation) and its world width and height (the x and y scale); the quad is
 *                    turned to the camera in the vertex shader, so it always faces it
 *   iBar             x the share done (< 0: not known, the sweep), y alpha, z the sweep's own phase (0..1)
 *
 * The edge is smoothed over one screen pixel (fwidth), so the capsule never has a stair-stepped or flickering rim, and
 * a faint light rim one pixel wide sets the dark track off a dark room. Not known: the track glows faintly in the fill
 * colour (UNKNOWN_BASE, "at work") and a block of fill a third of its length glides to and fro inside it, once every
 * SWEEP_S; with reduced motion the block holds still at the centre. Colours are linear radiance; the fill peaks at BAR_PEAK in its brightest
 * channel, under the bloom threshold.
 */
import * as THREE from "three";
import { LED_STATE_HEX } from "@/ui/labels";
import { ledRadiance } from "../figureShaderLed";
import { SWEEP_S } from "./progressBar";

/**
 * Brightest channel of the fill, as the figures' LEDs (1), and a share of white mixed in (final-look review: "nearly
 * invisible" against the dusk): the processing blue lifted to a bright, still blue (luminance about 0.45, far under the
 * bloom threshold, progressBar.test.ts).
 */
export const BAR_PEAK = 1;
/** final-fix review ("pale, no visible fill"): 0.22 → 0.15, a more saturated blue on the dark track, still luminance ≥ 0.35. */
export const FILL_WHITE = 0.15;
/** The track: a dark slate, opaque, so the fill reads on the bright sunset as on the dark glazing… */
export const TRACK_HEX = "#0b111d";
export const TRACK_ALPHA = 0.96;
/** …and a light rim (a share of white over the outermost pixel of the capsule) sets the dark track off a dark room. */
export const RIM_LIGHT = 0.32;
/** Not known: the share of the fill colour the whole track glows at, under the moving band (0.5 → 0.28: the band reads as fill). */
export const UNKNOWN_BASE = 0.28;
/**
 * Not known: half the length of the block that glides to and fro inside the track (a share of the bar). It never leaves
 * the bar, so at any moment a third of it is lit in the fill colour; it claims no share (it moves both ways).
 */
export const INDETERMINATE_HALF = 0.17;

/** The fill's radiance (linear): the processing LED's colour at BAR_PEAK, FILL_WHITE of the way to white. */
export function barFillColor(): THREE.Color {
  return ledRadiance(LED_STATE_HEX.WORKING.hex, BAR_PEAK).lerp(new THREE.Color(BAR_PEAK, BAR_PEAK, BAR_PEAK), FILL_WHITE);
}

/** Shared by every floor's bars: seconds, and 1 while reduced motion holds the sweep still. */
export const BAR_SHARED = { uTime: { value: 0 }, uStill: { value: 0 } };

let material: THREE.ShaderMaterial | null = null;
export function progressBarMaterial(): THREE.ShaderMaterial {
  if (material) return material;
  material = new THREE.ShaderMaterial({
    name: "progress-bar",
    uniforms: {
      ...BAR_SHARED,
      uFill: { value: barFillColor() },
      uTrack: { value: new THREE.Color(TRACK_HEX) },
      uTrackAlpha: { value: TRACK_ALPHA },
    },
    defines: { RIM_LIGHT: RIM_LIGHT.toFixed(3), UNKNOWN_BASE: UNKNOWN_BASE.toFixed(3), INDETERMINATE_HALF: INDETERMINATE_HALF.toFixed(3) },
    vertexShader: /* glsl */ `
      attribute vec3 iBar;
      varying vec2 vP;
      varying vec2 vSize;
      varying vec3 vBar;
      void main() {
        vec2 size = vec2(length(instanceMatrix[0].xyz), length(instanceMatrix[1].xyz));
        vec4 c = modelViewMatrix * vec4(instanceMatrix[3].xyz, 1.0);
        c.xy += position.xy * size;
        vP = position.xy * size;
        vSize = size;
        vBar = iBar;
        gl_Position = projectionMatrix * c;
      }`,
    fragmentShader: /* glsl */ `
      uniform vec3 uFill;
      uniform vec3 uTrack;
      uniform float uTrackAlpha;
      uniform float uTime;
      uniform float uStill;
      varying vec2 vP;
      varying vec2 vSize;
      varying vec3 vBar;
      void main() {
        float r = vSize.y * 0.5;
        vec2 q = abs(vP) - vec2(vSize.x * 0.5 - r, 0.0);
        float d = length(max(q, 0.0)) - r;
        float aa = max(fwidth(d), 1e-5);
        float shape = clamp(0.5 - d / aa, 0.0, 1.0);
        // The rim: the outermost pixel inside the edge, faded in and out over a pixel either side (never a hard line).
        float rim = smoothstep(-2.0 * aa, -aa, d) * (1.0 - smoothstep(-aa, 0.0, d));
        float u = vP.x / vSize.x + 0.5;
        float lit;
        if (vBar.x >= 0.0) {
          float au = max(fwidth(u), 1e-5);
          lit = 1.0 - smoothstep(vBar.x - au, vBar.x + au, u);
        } else {
          // Not known: a block a third of the track long glides to and fro inside it, so a coloured fill is always on
          // show (final-fix review: the band that ran off the ends left a pale, empty-looking bar much of the time).
          float at = uStill > 0.5 ? 0.5 : 0.5 + (0.5 - INDETERMINATE_HALF) * sin(6.2831853 * (uTime / ${SWEEP_S.toFixed(2)} + vBar.z));
          float au = max(fwidth(u), 1e-5);
          float block = 1.0 - smoothstep(INDETERMINATE_HALF - au, INDETERMINATE_HALF + au, abs(u - at));
          lit = UNKNOWN_BASE + (1.0 - UNKNOWN_BASE) * block;
        }
        vec3 rgb = mix(mix(uTrack, uFill, lit), vec3(1.0), RIM_LIGHT * rim * (1.0 - lit));
        float a = mix(uTrackAlpha, 1.0, lit) * shape * vBar.y;
        if (a <= 0.002) discard;
        gl_FragColor = vec4(rgb, a);
      }`,
    transparent: true,
    depthWrite: false,
    depthTest: true,
  });
  return material;
}

/** A unit quad (−0.5 … 0.5) with room for `count` bars' `iBar`. */
export function progressBarGeometry(count: number): THREE.BufferGeometry {
  const g = new THREE.PlaneGeometry(1, 1);
  g.setAttribute("iBar", new THREE.InstancedBufferAttribute(new Float32Array(Math.max(1, count) * 3), 3).setUsage(THREE.DynamicDrawUsage));
  return g;
}
