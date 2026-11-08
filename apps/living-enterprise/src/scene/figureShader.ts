/**
 * Clothes and faces painted per pixel on the bare mannequin, from the mesh's rest pose: arms out, so
 * every region can be told by position alone. Painting in the shader keeps edges crisp however few
 * vertices cross them (colours per vertex bled skin into collars), costs no geometry, and is the same
 * program for everyone: a person is only a set of uniforms.
 *
 * Rest-pose landmarks (metres), measured on the rig: hips y 0.92, shoulders y 1.44, wrist |x| 0.74,
 * neck base y 1.52, soles y 0, ankle y 0.11, chest centre z -0.05.
 */
import * as THREE from "three";

export interface Dress {
  skin: string; hair: string; jacket: string; trousers: string; shoe: string; shirt: string; tie: string;
  /** Digital workers' classification colour, lit on the person; null for humans, who have no light on them. */
  accent: string | null;
  hasTie: boolean;
  /** A staff ID on a lanyard: everyone wears one (a digital worker's is lit in its kind's colour). */
  lanyard: string | null;
}
export interface HeadBox { x: number; y: number; z: number; rx: number; ry: number; rz: number }

const PAINT = /* glsl */ `
varying vec3 vRest;
uniform vec3 uSkin, uHair, uJacket, uTrousers, uShoe, uShirt, uTie, uAccent, uLanyard, uHeadC, uHeadR;
uniform float uGlow, uHasTie, uHasLanyard, uBlink, uDigital;

float below(float v, float a) { float w = max(fwidth(v), 1e-4); return 1.0 - smoothstep(a - w, a + w, v); }
float above(float v, float a) { return 1.0 - below(v, a); }
float inside(float v, float a, float b) { return above(v, a) * below(v, b); }
float ellipse(vec2 d, vec2 r) { float q = length(d / r); float w = max(fwidth(q), 1e-3); return 1.0 - smoothstep(1.0 - w, 1.0 + w, q); }

vec3 figureFace(vec3 p) {
  vec3 c = uSkin;
  float rx = uHeadR.x; float ry = uHeadR.y;
  vec2 q = vec2(abs(p.x - uHeadC.x), p.y - uHeadC.y);
  float front = smoothstep(0.0, 0.025, p.z - uHeadC.z);
  // Shade under the jaw, down the neck; a little warmth on the cheeks.
  c *= mix(0.74, 1.0, smoothstep(-ry * 1.08, -ry * 0.78, q.y));
  float cheek = 1.0 - smoothstep(0.0, rx * 0.42, length(q - vec2(rx * 0.55, -ry * 0.24)));
  c = mix(c, c * vec3(1.07, 0.88, 0.84), 0.55 * cheek * front);
  // Eye sockets deep enough to read from across the floor, a brow ridge above them and a cheekbone
  // catching the light beneath: without these the face flattens to a mannequin at ten metres.
  vec2 e = q - vec2(rx * 0.40, ry * 0.07);
  float socket = 1.0 - smoothstep(0.0, rx * 0.36, length(e * vec2(1.0, 1.45)));
  c = mix(c, c * 0.68, 0.6 * socket * front);
  float ridge = 1.0 - smoothstep(0.0, ry * 0.06, abs(q.y - ry * 0.3)) ;
  c = mix(c, c * 1.08, 0.5 * ridge * smoothstep(rx * 0.1, rx * 0.5, q.x) * (1.0 - smoothstep(rx * 0.75, rx * 0.95, q.x)) * front);
  float cheekbone = 1.0 - smoothstep(0.0, rx * 0.3, length((q - vec2(rx * 0.62, -ry * 0.12)) * vec2(1.0, 1.6)));
  c = mix(c, c * 1.07, 0.45 * cheekbone * front);
  float temple = smoothstep(rx * 0.7, rx * 1.0, q.x) * inside(q.y, -ry * 0.1, ry * 0.45);
  c = mix(c, c * 0.88, 0.5 * temple * front);
  float bridge = below(q.x, rx * 0.13) * inside(q.y, -ry * 0.28, ry * 0.08) * smoothstep(rx * 0.02, rx * 0.13, q.x);
  c = mix(c, c * 0.8, 0.62 * bridge * front);
  // The tip of the nose catches the light; the shadow under it gives it length.
  c = mix(c, c * 1.1, 0.7 * (1.0 - smoothstep(0.0, rx * 0.14, length(q - vec2(0.0, -ry * 0.2)))) * front);
  c = mix(c, c * 0.74, 0.7 * below(q.x, rx * 0.15) * inside(q.y, -ry * 0.335, -ry * 0.27) * front);
  float nostril = ellipse(q - vec2(rx * 0.095, -ry * 0.285), vec2(rx * 0.05, ry * 0.022));
  c = mix(c, c * 0.5, 0.75 * nostril * front);
  // Brows, in the hair's colour, arched and thick enough to survive distance.
  float bx = e.x / (rx * 0.27);
  float brow = below(abs(bx), 1.0) * below(abs(e.y - ry * (0.205 - 0.05 * bx * bx)), ry * (0.034 - 0.012 * abs(bx)));
  c = mix(c, uHair, 0.92 * brow * front);
  // Eyes: white, iris, pupil, a dark line along the upper lid; closed for a moment on a blink.
  vec2 er = vec2(rx * 0.19, ry * 0.058);
  float eye = ellipse(e, er);
  vec3 ec = vec3(0.86, 0.85, 0.82);
  ec = mix(ec, vec3(0.1, 0.06, 0.04), ellipse(e, vec2(rx * 0.115, rx * 0.115)));
  ec = mix(ec, vec3(0.012), ellipse(e, vec2(rx * 0.05, rx * 0.05)));
  ec = mix(ec, vec3(1.0), ellipse(e - vec2(-rx * 0.025, rx * 0.035), vec2(rx * 0.018, rx * 0.018)));
  c = mix(c, mix(ec, c * 0.86, uBlink), eye * front);
  float lidY = er.y * (1.0 - clamp(e.x * e.x / (er.x * er.x), 0.0, 1.0));
  float lid = below(abs(e.x), er.x * 1.08) * below(abs(e.y - sqrt(lidY * er.y)), ry * 0.013);
  c = mix(c, uHair * 0.6, 0.95 * lid * front);
  // Mouth: a dark parting line, the lips around it, the faintest smile.
  float mx = q.x / (rx * 0.3);
  float my = q.y + ry * 0.58 - ry * 0.018 * mx * mx;
  float lips = below(abs(mx), 1.0) * below(abs(my), ry * (0.055 * (1.0 - mx * mx * 0.7)));
  c = mix(c, mix(uSkin, vec3(0.44, 0.13, 0.13), 0.55), lips * front);
  c = mix(c, vec3(0.13, 0.04, 0.04), below(abs(mx), 0.96) * below(abs(my), ry * 0.0085) * front);
  return c;
}

vec3 figurePaint(vec3 p, out vec3 emit, out float rough) {
  emit = vec3(0.0);
  float X = abs(p.x);
  float y = p.y;
  float fr = step(-0.05, p.z);

  // Jacket, the default.
  vec3 c = uJacket;
  float r = 0.84;

  // The open V of the jacket: lapels either side, shirt and tie in it.
  float vh = mix(0.012, 0.084, smoothstep(1.13, 1.49, y));
  float lapelW = 0.04 * smoothstep(1.12, 1.26, y);
  float lapel = fr * inside(X, vh, vh + lapelW) * inside(y, 1.12, 1.47);
  // Soft cloth: darker towards the flanks and under the chest, so a plain jacket is not one flat colour.
  c *= mix(1.0, 0.82, smoothstep(0.1, 0.22, X)) * mix(0.9, 1.0, smoothstep(1.05, 1.22, y));
  c = mix(c, c * 0.68, lapel);
  c = mix(c, c * 0.55, fr * below(abs(X - (vh + lapelW)), 0.0018) * inside(y, 1.16, 1.47));
  float notch = fr * below(abs(y - 1.375 - (X - vh) * 0.25), 0.0025) * inside(X, vh + lapelW * 0.35, vh + lapelW + 0.002);
  c = mix(c, c * 0.45, notch);
  float inV = fr * below(X, vh) * above(y, 1.12);
  c = mix(c, uShirt, inV);
  r = mix(r, 0.68, inV);
  float tieHalf = y > 1.475 ? 0.0175 : mix(0.024, 0.0125, smoothstep(1.13, 1.475, y));
  float tieTip = below(X, (y - 1.095) * 0.72);
  float tie = uHasTie * below(X, tieHalf) * tieTip * inside(y, 1.1, 1.52) * fr;

  // Collar band round the neck, wings either side of the knot, then the jacket's own collar behind it.
  float collar = inside(y, 1.47, 1.565) * below(X, 0.095);
  c = mix(c, uShirt, collar * fr);
  c = mix(c, uJacket * 0.72, collar * (1.0 - fr));
  float wing = fr * inside(X, 0.017, 0.07) * inside(y, 1.44 + (0.07 - X) * 0.9, 1.53);
  c = mix(c, uShirt * 1.08, wing);
  c = mix(c, uShirt * 0.5, fr * inside(X, 0.017, 0.072) * below(abs(y - (1.44 + (0.07 - X) * 0.9)), 0.0018));
  // The tie goes over the collar's wings, its knot at the throat.
  c = mix(c, uTie, tie);
  c = mix(c, c * 0.7, tie * below(abs(y - 1.475), 0.002));

  // Closure, buttons, pockets; a centre seam at the back; the sleeve seam at the shoulder.
  c = mix(c, c * 0.55, fr * below(abs(p.x), 0.0017) * inside(y, 0.985, 1.12));
  c = mix(c, c * 0.42, fr * ellipse(vec2(p.x - 0.006, y - 1.078), vec2(0.0075)));
  c = mix(c, c * 0.62, fr * inside(X, 0.082, 0.15) * below(abs(y - 1.03), 0.0024));
  c = mix(c, c * 0.5, (1.0 - fr) * below(X, 0.0022) * inside(y, 0.985, 1.46));
  c = mix(c, c * 0.72, below(abs(X - 0.208), 0.0022));

  // What each kind of person wears on the chest.
  if (uGlow > 0.5) {
    // Fine wool, a touch less matte than an ordinary jacket; the kind's colour only in a thin piping and a pin.
    r = mix(r, 0.74, 1.0 - inV);
    float piping = fr * below(abs(X - vh), 0.0016) * inside(y, 1.19, 1.47);
    float badge = step(0.0, p.z) * inside(p.x, 0.066, 0.09) * inside(y, 1.29, 1.305);
    c = mix(c, uAccent, max(piping, badge));
    emit += uAccent * (piping * 0.55 + badge * 0.5);
  }
  if (uHasLanyard > 0.5) {
    // Two straps from the collar, down to one card on the breastbone: a staff ID, unlit on a colleague;
    // on a digital worker a dark card with a lit stripe in the kind's colour.
    float strapX = mix(0.07, 0.004, smoothstep(1.54, 1.25, y));
    float strap = fr * below(abs(X - strapX), 0.0042) * inside(y, 1.245, 1.54);
    c = mix(c, uLanyard, strap);
    float card = fr * below(X, 0.03) * inside(y, 1.165, 1.25);
    c = mix(c, uGlow > 0.5 ? vec3(0.07, 0.085, 0.1) : vec3(0.8, 0.79, 0.74), card);
    c = mix(c, uLanyard, fr * below(X, 0.03) * inside(y, 1.232, 1.25));
    if (uGlow > 0.5) {
      float stripe = fr * below(X, 0.024) * below(abs(y - 1.19), 0.004);
      c = mix(c, uAccent, stripe);
      emit += uAccent * stripe * 1.1;
    } else {
      c = mix(c, vec3(0.2, 0.17, 0.15), fr * ellipse(vec2(p.x, y - 1.205), vec2(0.012, 0.016)));
      c = mix(c, vec3(0.38), fr * below(X, 0.022) * below(abs(y - 1.176), 0.0024));
    }
  }

  // Arms, out to the side in this pose: sleeve, a line of shirt cuff, the hand.
  float cuff = inside(X, 0.695, 0.736);
  c = mix(c, uShirt, cuff);
  c = mix(c, c * 0.78, below(abs(X - 0.695), 0.002));
  float hand = above(X, 0.736);

  // At the waist: a belt, then trousers with a pressed crease, then shoes. The jacket stops here:
  // lower, it wrapped the hips like a pair of briefs.
  c = mix(c, uTrousers * 0.5, inside(y, 0.975, 0.992) * below(X, 0.3));
  float legs = below(y, 0.975) * below(X, 0.3);
  vec3 tr = uTrousers;
  tr = mix(tr, tr * 1.3, fr * below(abs(X - 0.09), 0.003) * inside(y, 0.15, 0.86));
  tr *= mix(1.0, 0.86, smoothstep(0.03, 0.09, abs(X - 0.09)));
  c = mix(c, tr, legs);
  r = mix(r, 0.86, legs);
  float shoe = below(y, 0.118);
  c = mix(c, uShoe, shoe);
  r = mix(r, 0.36, shoe);
  c = mix(c, uShoe * 0.35, below(y, 0.02));

  // Skin: face and neck above the collar, and the hands.
  float head = above(y, 1.565);
  vec3 skin = head > 0.0 ? figureFace(p) : uSkin;
  float bare = max(head, hand);
  c = mix(c, skin, bare);
  r = mix(r, 0.6, bare);
  if (uDigital > 0.5) {
    // The one digital trait on the face: a thin line of light at each temple, in front of the ear and
    // under the hairline, in the kind's colour. Subtle at the default camera, clear close up.
    vec2 q = vec2(abs(p.x - uHeadC.x), p.y - uHeadC.y);
    float side = smoothstep(uHeadR.x * 0.72, uHeadR.x * 0.86, q.x);
    float temple = head * side * below(abs(p.z - uHeadC.z - uHeadR.z * 0.3), 0.0032) * inside(q.y, -uHeadR.y * 0.3, uHeadR.y * 0.12);
    c = mix(c, uAccent, temple);
    emit += uAccent * temple * 1.5;
  }
  rough = r;
  return c;
}
`;

/**
 * A soft light from the viewer's side, on figures only. Everyone in this office has a dusk window
 * behind someone's shoulder: without it, a person against the glass goes black and loses their face.
 */
const CAMERA_FILL = "totalEmissiveRadiance += diffuseColor.rgb * 0.24 * max(dot(normal, normalize(vViewPosition)), 0.0);";

/** The same fill on what is attached to a figure (hair, ears, glasses), or it would not match the skin. */
export function withCameraFill(m: THREE.MeshStandardMaterial): THREE.MeshStandardMaterial {
  m.onBeforeCompile = (shader) => { shader.fragmentShader = shader.fragmentShader.replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>\n  ${CAMERA_FILL}`); };
  m.customProgramCacheKey = () => "figure-detail-1";
  return m;
}

const color = (hex: string) => new THREE.Color(hex);

/** One material per person, one shader program between them all. Everyone is solid and matte; a digital worker's light is in its piping, ID and temple line only. */
export function bodyMaterial(dress: Dress, head: HeadBox): THREE.MeshStandardMaterial {
  const digital = dress.accent !== null;
  const m = new THREE.MeshStandardMaterial({ color: "#ffffff", roughness: 0.84, metalness: 0, envMapIntensity: 0.8, transparent: false, opacity: 1 });
  const blink = { value: 0 };
  const uniforms = {
    uSkin: { value: color(dress.skin) }, uHair: { value: color(dress.hair) }, uJacket: { value: color(dress.jacket) },
    uTrousers: { value: color(dress.trousers) }, uShoe: { value: color(dress.shoe) }, uShirt: { value: color(dress.shirt) },
    uTie: { value: color(dress.tie) }, uAccent: { value: color(dress.accent ?? "#000000") }, uLanyard: { value: color(dress.lanyard ?? "#000000") },
    uHeadC: { value: new THREE.Vector3(head.x, head.y, head.z) }, uHeadR: { value: new THREE.Vector3(head.rx, head.ry, head.rz) },
    uGlow: { value: digital ? 1 : 0 }, uHasTie: { value: dress.hasTie ? 1 : 0 }, uHasLanyard: { value: dress.lanyard ? 1 : 0 }, uBlink: blink, uDigital: { value: digital ? 1 : 0 },
  };
  m.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = `varying vec3 vRest;\n${shader.vertexShader}`.replace("#include <begin_vertex>", "#include <begin_vertex>\n  vRest = position;");
    shader.fragmentShader = `${PAINT}\n${shader.fragmentShader}`
      .replace("#include <color_fragment>", "vec3 figEmit; float figRough; diffuseColor.rgb = figurePaint(vRest, figEmit, figRough);")
      .replace("#include <roughnessmap_fragment>", "#include <roughnessmap_fragment>\n  roughnessFactor = figRough;")
      .replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>\n  totalEmissiveRadiance += figEmit;\n  ${CAMERA_FILL}`);
  };
  m.customProgramCacheKey = () => "figure-body-7";
  m.userData.blink = blink;
  return m;
}
