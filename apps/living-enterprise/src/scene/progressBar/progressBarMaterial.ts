/**
 * The progress bars' one material and geometry (progressBar.ts, ProgressBars.tsx): a camera-facing quad per bar,
 * instanced, shaded as a rounded capsule with a solid dark track and a saturated blue filling it.
 *
 * Per instance:
 *   instanceMatrix   the bar's centre (translation) and its world width and height (the x and y scale); the quad is
 *                    turned to the camera in the vertex shader, so it always faces it
 *   iBar             x the share done (< 0: not known, the sweep), y alpha, z the sweep's own phase (0..1)
 *
 * The edge is smoothed over one screen pixel (fwidth), so the capsule never has a stair-stepped or flickering rim, and
 * a light rim one pixel wide draws the whole length of the dark track on any background, a dark monitor included (review r3-2:
 * against one, only the fill showed and the bar read as a dash). A small tail at its foot points down at the head under it. Not known:
 * the track stays dark and a block of fill glides to and fro inside it, once every SWEEP_S; with reduced motion the block holds still
 * at the centre. Colours are linear radiance; the fill peaks at BAR_PEAK in its brightest channel, under the bloom threshold.
 */
import * as THREE from "three";
import { ledRadiance } from "../figureShaderLed";
import { SWEEP_S } from "./progressBar";

/** Brightest channel of the fill, as the figures' LEDs (1). */
export const BAR_PEAK = 1;
/**
 * The fill: the processing blue's family, a touch towards cyan (LED_HEX.processing #3b8cff at luminance 0.27 needs white mixed in to
 * reach a bright bar, and white is what read as pale, review r3-2). Saturated AND bright: display saturation 0.85, luminance 0.37,
 * so it holds at least 7 : 1 on the track (progressBar.test.ts), far under the bloom threshold.
 */
export const BAR_FILL_HEX = "#27adff";
/** The track: a dark slate, fully opaque, so the fill reads on the bright sunset as on the dark glazing… */
export const TRACK_HEX = "#0b111d";
export const TRACK_ALPHA = 1;
/** …and a light rim (a share of white over the outermost pixel of the capsule) draws the track's whole length on a dark monitor as on a dark room. */
export const RIM_LIGHT = 0.55;
/**
 * Not known: half the length of the block that glides to and fro inside the track (a share of the bar). It never leaves
 * the bar, so at any moment about half of it is lit in the fill colour; it claims no share (it moves both ways).
 */
export const INDETERMINATE_HALF = 0.24;
/** The tail under the capsule, pointing at its owner's head: its height, a share of the bar's height. It closes the gap (BAR_GAP_*); half as wide as tall on each side. */
export const BAR_TAIL = 0.55;

/** The fill's radiance (linear): BAR_FILL_HEX at BAR_PEAK. */
export function barFillColor(): THREE.Color {
  return ledRadiance(BAR_FILL_HEX, BAR_PEAK);
}

/** WCAG contrast of two linear colours as they stand: the measure the fill and the track are held to. */
export function contrastRatio(a: THREE.Color, b: THREE.Color): number {
  const lum = (c: THREE.Color) => 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b;
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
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
    defines: { RIM_LIGHT: RIM_LIGHT.toFixed(3), INDETERMINATE_HALF: INDETERMINATE_HALF.toFixed(3), BAR_TAIL: BAR_TAIL.toFixed(3) },
    vertexShader: /* glsl */ `
      attribute vec3 iBar;
      varying vec2 vP;
      varying vec2 vSize;
      varying vec3 vBar;
      void main() {
        vec2 size = vec2(length(instanceMatrix[0].xyz), length(instanceMatrix[1].xyz));
        vec4 c = modelViewMatrix * vec4(instanceMatrix[3].xyz, 1.0);
        // Taller than the capsule on both sides by the tail, so the bar's centre stays where it is placed.
        vec2 quad = position.xy * vec2(size.x, size.y * (1.0 + 2.0 * BAR_TAIL));
        c.xy += quad;
        vP = quad;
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
        float capsule = length(max(q, 0.0)) - r;
        // The tail: a small triangle from the capsule's foot down to a point over the head.
        float th = vSize.y * BAR_TAIL;
        float tail = max((abs(vP.x) * th - (vP.y + r + th) * th * 0.5) / (th * 1.118), vP.y);
        float d = min(capsule, tail);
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
          // show on a dark track (final-fix review: the band that ran off the ends left a pale, empty-looking bar much of the
          // time; review r3-2: so did a track lit at 28 % of the fill, the "blue pill").
          float at = uStill > 0.5 ? 0.5 : 0.5 + (0.5 - INDETERMINATE_HALF) * sin(6.2831853 * (uTime / ${SWEEP_S.toFixed(2)} + vBar.z));
          float au = max(fwidth(u), 1e-5);
          float block = 1.0 - smoothstep(INDETERMINATE_HALF - au, INDETERMINATE_HALF + au, abs(u - at));
          lit = block;
        }
        lit *= 1.0 - smoothstep(-aa, 0.0, capsule);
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
