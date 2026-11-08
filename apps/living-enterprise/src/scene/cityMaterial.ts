/**
 * Procedural facade shader for the intro city and the HQ tower. Windows are computed in WORLD
 * space (metres), so every building — whatever its instance scale — gets windows of the same
 * physical size: a stable grid of lit / dark cells with warm or cool tints, spandrel bands between
 * floors, a haze gradient towards the top, and scene fog. No textures, one draw call per mesh.
 * Instanced city blocks carry their own look in the instance colour (glass or punched-concrete
 * facade, how busy, plant room or not), roofs get a parapet rim, and an optional aerial perspective
 * (`airDistance`) veils distant blocks so the skyline steps back in layers.
 */
import * as THREE from "three";
import type { DayLook } from "@/engine/daylight";
import { RIVER, RIVER_HALF_WIDTH } from "./saigon";

export interface FacadeOptions {
  /** Window cell size (width, height) in metres. */
  cell?: [number, number];
  /** Share of lit windows, 0..1. */
  litRatio?: number;
  /** Lit-window brightness multiplier (> 1 pushes into bloom). */
  glow?: number;
  base?: string;
  warm?: string;
  cool?: string;
  /** Share of lit windows that are warm (incandescent) vs cool (screens/LED). */
  warmShare?: number;
  seed?: number;
  /** World y of the ground and the height above which the haze fade is complete. */
  groundY?: number;
  hazeHeight?: number;
  /** Sky/haze colour the upper storeys fade towards. */
  haze?: string;
  /** How mirror-like unlit glass is, 0..1 (the HQ curtain wall is higher than the city). */
  mirror?: number;
  /** Off for landmarks: they must stand clear against the sky, not fade into the haze. */
  fog?: boolean;
  /** Metres beyond which the window grid dissolves into its average. */
  detailFar?: number;
  /** Stands out from the city when the intro darkens it. */
  hero?: boolean;
  /** Base colour of the punched-concrete facade style (instance colour r = 1). */
  concrete?: string;
  /** Metres over which the dusk air veils a block (aerial perspective); 0 = none (landmarks, the HQ). */
  airDistance?: number;
}

const VERT = /* glsl */ `
  #include <common>
  #include <fog_pars_vertex>
  varying vec3 vWorld;
  varying vec3 vNormalW;
  // Per building (instance colour): facade style (0 glass .. 1 punched concrete), lit share / 2, kind / 2.
  varying vec3 vInst;
  // Metres from this point to the box's side faces along x and z (the roof's edge); large when not instanced.
  varying vec2 vEdge;
  void main() {
    mat4 model = modelMatrix;
    vEdge = vec2(1e4);
    #ifdef USE_INSTANCING
      model = modelMatrix * instanceMatrix;
      vEdge = (0.5 - abs(position.xz)) * vec2(length(model[0].xyz), length(model[2].xyz));
    #endif
    vInst = vec3(0.0, 0.5, 0.0);
    #ifdef USE_INSTANCING_COLOR
      vInst = instanceColor;
    #endif
    vec4 wp = model * vec4(position, 1.0);
    vWorld = wp.xyz;
    vNormalW = normalize(mat3(model) * normal);
    vec4 mvPosition = viewMatrix * wp;
    gl_Position = projectionMatrix * mvPosition;
    #include <fog_vertex>
  }
`;

const FRAG = /* glsl */ `
  #include <common>
  #include <fog_pars_fragment>
  uniform vec2 uCell;
  uniform float uLitRatio;
  uniform float uGlow;
  uniform vec3 uBase;
  uniform vec3 uWarm;
  uniform vec3 uCool;
  uniform float uWarmShare;
  uniform float uSeed;
  uniform float uGroundY;
  uniform float uHazeHeight;
  uniform vec3 uHaze;
  uniform float uMirror;
  uniform float uDetailFar;
  uniform float uDim;
  uniform vec3 uSkyLow;
  uniform vec3 uSkyHigh;
  uniform vec3 uConcrete;
  uniform float uAirDist;
  varying vec3 vWorld;
  varying vec3 vNormalW;
  varying vec3 vInst;
  varying vec2 vEdge;

  float hash12(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031 + uSeed);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
  }

  void main() {
    vec3 n = normalize(vNormalW);
    vec3 toCam = cameraPosition - vWorld;
    float camDist = length(toCam);
    vec3 v = toCam / camDist;
    // Glass reflects the dusk sky: warm at the horizon, violet higher up, stronger at grazing angles.
    vec3 r = reflect(-v, n);
    vec3 skyRef = mix(uSkyLow, uSkyHigh, smoothstep(-0.05, 0.45, r.y));
    float fresnel = pow(1.0 - max(dot(v, n), 0.0), 3.0);
    // The building's own character: glass curtain wall or punched concrete, how busy it is, and
    // whether this box is a rooftop plant room (louvres all round, no windows).
    float style = vInst.r;
    float litMul = vInst.g * 2.0;
    float plantRoom = step(1.5, vInst.b * 2.0 + 0.25);
    vec3 base = mix(uBase, uConcrete, style);
    vec3 col = base * 0.9;
    if (abs(n.y) < 0.5) {
      // Facade: pick the horizontal axis that runs along this wall.
      float along = abs(n.x) > abs(n.z) ? vWorld.z : vWorld.x;
      // Offset by the wall's constant coordinate so neighbouring buildings never share a pattern.
      float wallId = floor((abs(n.x) > abs(n.z) ? vWorld.x : vWorld.z) * 0.37);
      vec2 uv = vec2(along, vWorld.y - uGroundY) / uCell;
      vec2 cell = floor(uv);
      vec2 f = fract(uv);
      // Rhythm, so no facade reads as one repeated cell: a wider pier every 4th bay, and a plant-room
      // floor (louvres, no windows) every 9th storey.
      float bay = mod(cell.x + floor(wallId * 3.0), 4.0);
      float pier = step(bay, 0.5);
      float plant = max(step(8.5, mod(cell.y + floor(wallId * 5.0), 9.0)), plantRoom);
      // Concrete facades have smaller, punched windows; glass ones run nearly wall to wall.
      float side = mix(0.16, 0.3, style);
      float inWin = step(side + 0.16 * pier, f.x) * step(f.x, 1.0 - side) * step(mix(0.22, 0.32, style), f.y) * step(f.y, 0.80) * (1.0 - plant);
      float r = hash12(cell + wallId * 17.0);
      // Offices light up by zone (a tenant, a team), not window by window: the chance a window is lit
      // follows a zone of 5 bays on its floor.
      float zone = hash12(vec2(floor(cell.x / 5.0), cell.y) * 1.37 + wallId * 3.1);
      float lit = step(r, clamp(uLitRatio * litMul * (0.15 + 1.7 * zone), 0.0, 0.95));
      // A lit room is brightest just under its ceiling lights.
      float bright = (0.35 + 0.65 * hash12(cell * 3.1 + 7.0 + wallId)) * (0.7 + 0.5 * smoothstep(0.3, 0.8, f.y));
      vec3 tint = hash12(cell * 5.7 + 2.0) < uWarmShare ? uWarm : uCool;
      vec3 glass = mix(base * 0.55 + vec3(0.02, 0.03, 0.06), skyRef, uMirror * (1.0 - 0.7 * style) * (0.35 + 0.65 * fresnel));
      vec3 win = mix(glass, tint * bright * uGlow, lit);
      // Blinds drawn part-way down in some windows: a softer, paler top to the pane.
      float blind = hash12(cell * 2.3 + 11.0 + wallId);
      float shade = step(0.55, blind) * step(0.80 - (blind - 0.55) * 1.1, f.y);
      win = mix(win, mix(base * 1.6 + uHaze * 0.08, tint * uGlow * 0.55, lit), shade * 0.85);
      col = mix(base, win, inWin);
      // Louvres on the plant-room floors.
      col = mix(col, base * (0.75 + 0.35 * step(0.5, fract(f.y * 6.0))), plant);
      // Far away the grid dissolves into its average, so distant blocks stop reading as tiled pixels.
      vec3 average = mix(base, glass, 0.6) + mix(uCool, uWarm, uWarmShare) * uLitRatio * litMul * (1.0 - plantRoom) * uGlow * 0.3;
      col = mix(col, average, smoothstep(uDetailFar * 0.28, uDetailFar, camDist));
      // Spandrel band every floor reads as a darker line.
      col *= 0.85 + 0.15 * step(0.08, f.y);
    } else if (n.y > 0.5) {
      // Roof: dark gravel in patches, a paler parapet along the edge so each block's outline reads from above.
      float grit = hash12(floor(vWorld.xz * 0.6));
      col = base * (0.6 + 0.3 * grit) + uHaze * 0.1;
      float rim = 1.0 - step(0.7, min(vEdge.x, vEdge.y));
      col = mix(col, base * 1.7 + uHaze * 0.2, rim);
    }
    // Haze: upper storeys fade towards the sky colour (fog does the rest with distance).
    float h = clamp((vWorld.y - uGroundY) / uHazeHeight, 0.0, 1.0);
    col = mix(col, col * 0.55 + uHaze * 0.25, h * 0.5);
    // Aerial perspective: the further a block, the more of the dusk air lies in front of it, so the
    // skyline steps back in layers instead of one flat band.
    if (uAirDist > 0.0) col = mix(col, uHaze * 0.7, (1.0 - exp(-camDist / uAirDist)) * 0.8);
    gl_FragColor = vec4(col * uDim, 1.0);
    #include <fog_fragment>
    #include <colorspace_fragment>
  }
`;

/** How bright the city is: the intro takes it down so HQ reads first, then brings it back. Shared by every block. */
export const CITY_DIM = { value: 1 };

/**
 * Time of day (R-22): every facade, the office glass and the ground are tuned together, from one look
 * (engine/daylight.ts), by writing their uniforms. A material registers itself on creation and leaves when
 * disposed. No shader changes and no extra draw call: the glass mirrors another sky, more or fewer windows
 * are lit, the haze follows the fog. At the dusk look nothing differs from the values they were built with.
 */
interface Tuned { mat: THREE.ShaderMaterial; kind: "facade" | "ground" | "office"; baseLit: number; baseHaze: THREE.Color }
const TUNED = new Set<Tuned>();
const DUSK_FOG = new THREE.Color("#8a6a86");
const _fog = new THREE.Color();

function register(mat: THREE.ShaderMaterial, kind: Tuned["kind"], baseLit = 0, haze = "#000000"): THREE.ShaderMaterial {
  const entry: Tuned = { mat, kind, baseLit, baseHaze: new THREE.Color(haze) };
  TUNED.add(entry);
  mat.addEventListener("dispose", () => TUNED.delete(entry));
  return mat;
}

/** The materials currently tuned by `applyCityLook` (the unit test counts them). */
export const tunedCount = (): number => TUNED.size;

export function applyCityLook(look: DayLook): void {
  // Haze follows the fog: each channel scaled by how far the fog has moved from the dusk fog (a ratio in linear light).
  _fog.set(look.fog);
  const ratio = [_fog.r / DUSK_FOG.r, _fog.g / DUSK_FOG.g, _fog.b / DUSK_FOG.b];
  for (const { mat, kind, baseLit, baseHaze } of TUNED) {
    const u = mat.uniforms;
    if (kind === "ground") {
      u.uSkyLow.value.set(look.waterLow);
      u.uSkyHigh.value.set(look.waterHigh);
      continue;
    }
    u.uSkyLow.value.set(look.glassLow);
    u.uSkyHigh.value.set(look.glassHigh);
    if (kind === "facade") {
      u.uLitRatio.value = baseLit * look.litWindows;
      u.uHaze.value.setRGB(Math.min(1, baseHaze.r * ratio[0]), Math.min(1, baseHaze.g * ratio[1]), Math.min(1, baseHaze.b * ratio[2]));
    }
  }
}

export function facadeMaterial(o: FacadeOptions = {}): THREE.ShaderMaterial {
  const uniforms = THREE.UniformsUtils.merge([
    THREE.UniformsLib.fog,
    {
      uCell: { value: new THREE.Vector2(...(o.cell ?? [3.4, 3.8])) },
      uLitRatio: { value: o.litRatio ?? 0.42 },
      uGlow: { value: o.glow ?? 1.25 },
      uBase: { value: new THREE.Color(o.base ?? "#0a1024") },
      uWarm: { value: new THREE.Color(o.warm ?? "#ffd2a0") },
      uCool: { value: new THREE.Color(o.cool ?? "#9fc0ff") },
      uWarmShare: { value: o.warmShare ?? 0.45 },
      uSeed: { value: o.seed ?? 0.17 },
      uGroundY: { value: o.groundY ?? -62 },
      uHazeHeight: { value: o.hazeHeight ?? 160 },
      uHaze: { value: new THREE.Color(o.haze ?? "#2a2f58") },
      uMirror: { value: o.mirror ?? 0.4 },
      uDetailFar: { value: o.detailFar ?? 1500 },
      uDim: { value: 1 },
      uSkyLow: { value: new THREE.Color("#e8907a") },
      uSkyHigh: { value: new THREE.Color("#4a4488") },
      uConcrete: { value: new THREE.Color(o.concrete ?? "#3a3142") },
      uAirDist: { value: o.airDistance ?? 0 },
    },
  ]);
  if (!o.hero) uniforms.uDim = CITY_DIM;
  return register(new THREE.ShaderMaterial({ uniforms, vertexShader: VERT, fragmentShader: FRAG, fog: o.fog ?? true }), "facade", o.litRatio ?? 0.42, o.haze ?? "#2a2f58");
}

/**
 * The HQ's office storeys seen from outside: a full-height glass curtain wall, one band per floor,
 * with the warm interior showing through (ceiling light lines, a soft glow, desk and people
 * silhouettes), mullions every `mullion` metres, a dark slab edge at each floor and the dusk sky
 * reflected at grazing angles. World-space, so it matches the floor heights exactly. One draw call.
 */
export function officeGlassMaterial(o: { baseY: number; floorHeight: number; floors: number; slab: number; mullion?: number }): THREE.ShaderMaterial {
  return register(new THREE.ShaderMaterial({
    uniforms: {
      uBaseY: { value: o.baseY },
      uFloorH: { value: o.floorHeight },
      uFloors: { value: o.floors },
      uSlab: { value: o.slab },
      uMullion: { value: o.mullion ?? 1.5 },
      uWarm: { value: new THREE.Color("#ffd2a0") },
      uDeep: { value: new THREE.Color("#3a2a2c") },
      uSkyLow: { value: new THREE.Color("#e8907a") },
      uSkyHigh: { value: new THREE.Color("#4a4488") },
      uOpacity: { value: 1 },
    },
    transparent: true,
    vertexShader: /* glsl */ `
      varying vec3 vWorld; varying vec3 vNormalW;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorld = wp.xyz; vNormalW = normalize(mat3(modelMatrix) * normal);
        gl_Position = projectionMatrix * viewMatrix * wp;
      }`,
    fragmentShader: /* glsl */ `
      uniform float uBaseY, uFloorH, uFloors, uSlab, uMullion, uOpacity;
      uniform vec3 uWarm, uDeep, uSkyLow, uSkyHigh;
      varying vec3 vWorld; varying vec3 vNormalW;
      float hash(float x) { return fract(sin(x * 91.7) * 43758.5453); }
      void main() {
        vec3 n = normalize(vNormalW);
        vec3 v = normalize(cameraPosition - vWorld);
        float along = abs(n.x) > abs(n.z) ? vWorld.z : vWorld.x;
        float y = (vWorld.y - uBaseY) / uFloorH;
        float floorIx = floor(y);
        float fy = fract(y);
        float inSlab = 1.0 - step(uSlab / uFloorH, fy);
        // Interior: warm, brightest under the ceiling light lines, darker at desk height where furniture and people stand.
        float ceiling = exp(-pow((fy - 0.86) * 22.0, 2.0)) * 1.6;
        float glow = 0.55 + 0.45 * smoothstep(0.1, 0.9, fy);
        float bay = floor(along / uMullion);
        float desks = step(0.42, hash(bay * 1.7 + floorIx * 13.1)) * (1.0 - smoothstep(0.2, 0.36, fy)) * step(0.1, fy);
        float person = step(0.82, hash(bay * 3.3 + floorIx * 5.9)) * (1.0 - smoothstep(0.32, 0.46, fy)) * step(0.1, fy);
        vec3 inside = uWarm * (glow * 0.85 + ceiling) * (0.85 + 0.3 * hash(bay + floorIx * 7.0));
        inside = mix(inside, uDeep, clamp(desks * 0.65 + person * 0.8, 0.0, 0.85));
        // Glass: the dusk sky at grazing angles.
        vec3 r = reflect(-v, n);
        float fresnel = pow(1.0 - max(dot(v, n), 0.0), 3.0);
        vec3 col = mix(inside, mix(uSkyLow, uSkyHigh, smoothstep(-0.05, 0.45, r.y)), 0.12 + 0.6 * fresnel);
        // Mullions and the slab edge.
        float m = abs(fract(along / uMullion + 0.5) - 0.5) * uMullion;
        col = mix(vec3(0.05, 0.06, 0.1), col, smoothstep(0.03, 0.06, m));
        col = mix(col, vec3(0.06, 0.07, 0.11), inSlab);
        gl_FragColor = vec4(col, uOpacity);
        #include <colorspace_fragment>
      }`,
  }), "office");
}

/**
 * The ground of Saigon seen from a high floor: the river reflecting the dusk sky, with long streaks
 * of city light in the water, parks, and a faint grid of lit streets. One draw call.
 */
export function groundMaterial(groundY: number): THREE.ShaderMaterial {
  const uniforms = THREE.UniformsUtils.merge([
    THREE.UniformsLib.fog,
    {
      uSkyLow: { value: new THREE.Color("#f0a488") },
      uSkyHigh: { value: new THREE.Color("#3e3b7c") },
      uLand: { value: new THREE.Color("#141a2c") },
      uPark: { value: new THREE.Color("#1d3d2e") },
      uLight: { value: new THREE.Color("#ffc98a") },
      uHalfWidth: { value: RIVER_HALF_WIDTH },
      uGroundY: { value: groundY },
      uRiver: { value: RIVER.map(([x, z]) => new THREE.Vector2(x, z)) },
    },
  ]);
  uniforms.uDim = CITY_DIM;
  return register(new THREE.ShaderMaterial({
    uniforms,
    fog: true,
    vertexShader: /* glsl */ `
      #include <common>
      #include <fog_pars_vertex>
      varying vec3 vWorld;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorld = wp.xyz;
        vec4 mvPosition = viewMatrix * wp;
        gl_Position = projectionMatrix * mvPosition;
        #include <fog_vertex>
      }`,
    fragmentShader: /* glsl */ `
      #include <common>
      #include <fog_pars_fragment>
      #define RIVER_POINTS ${RIVER.length}
      uniform vec2 uRiver[RIVER_POINTS];
      uniform float uHalfWidth;
      uniform float uDim;
      uniform vec3 uSkyLow, uSkyHigh, uLand, uPark, uLight;
      varying vec3 vWorld;
      float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      float noise(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
        return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y); }
      void main() {
        vec2 p = vWorld.xz;
        float d = 1e9;
        float along = 0.0;
        for (int i = 1; i < RIVER_POINTS; i++) {
          vec2 a = uRiver[i - 1];
          vec2 ab = uRiver[i] - a;
          float u = clamp(dot(p - a, ab) / dot(ab, ab), 0.0, 1.0);
          float s = length(p - (a + ab * u));
          if (s < d) { d = s; along = dot(a, vec2(0.7, 0.3)) + u * length(ab); }
        }
        vec3 toCam = normalize(cameraPosition - vWorld);
        vec3 col;
        if (d < uHalfWidth) {
          // Water: the sky mirrored, stronger at grazing angles, with light streaks running out from each bank.
          float fresnel = pow(1.0 - max(toCam.y, 0.0), 2.5);
          col = mix(vec3(0.03, 0.05, 0.1), mix(uSkyHigh, uSkyLow, 0.35 + 0.65 * fresnel), 0.35 + 0.65 * fresnel);
          float column = noise(vec2(along * 0.045, 3.0));
          float fromBank = (uHalfWidth - d) / uHalfWidth;
          float streak = smoothstep(0.62, 0.86, column) * pow(1.0 - fromBank, 1.6);
          col += uLight * streak * 0.85;
        } else {
          float parks = smoothstep(0.62, 0.72, noise(p * 0.0034));
          col = mix(uLand, uPark, parks);
          // Riverside green, as the banks mostly are.
          col = mix(col, uPark, (1.0 - smoothstep(uHalfWidth, uHalfWidth + 70.0, d)) * 0.8);
          vec2 g = abs(fract(p / 120.0) - 0.5);
          float street = 1.0 - smoothstep(0.0, 0.035, min(g.x, g.y));
          col += uLight * street * (1.0 - parks) * 0.16;
        }
        gl_FragColor = vec4(col * uDim, 1.0);
        #include <fog_fragment>
        #include <colorspace_fragment>
      }`,
  }), "ground");
}
