/**
 * Clothes and faces painted per pixel on the bare mannequin, from the mesh's rest pose: arms out, so
 * every region can be told by position alone. Painting in the shader keeps edges crisp however few
 * vertices cross them (colours per vertex bled skin into collars), costs no geometry, and is the same
 * program for everyone: a person is only a set of uniforms.
 *
 * A digital worker is a person too (owner design sheet 2026-11-08): its own face, skin and hair, in a
 * silver-grey tech uniform (an open-necked jacket with lapels and a hem, mid-grey trousers, modern shoes) with a staff
 * badge on a lanyard and the role on a shoulder icon (figureShaderBadge.ts), and status LEDs in four places
 * only (figureShaderLed.ts): the collar, the shoulders and arms, the "DW//" logo on the chest and a line down
 * the back. People wear their own clothes and no light.
 *
 * Rest-pose landmarks (metres), measured on the rig: hips y 0.92, shoulders y 1.44, wrist |x| 0.74,
 * neck base y 1.52, soles y 0, ankle y 0.11, chest centre z -0.05; the arms' axis y 1.44, z -0.063;
 * the legs' |x| 0.085, z -0.01; the crotch y 0.83.
 */
import * as THREE from "three";
import { BADGE_GLSL, badgeCodes, BADGE_LEN, type BadgeText } from "./figureShaderBadge";
import { DW_GLSL } from "./figureShaderDw";
import { FACE_GLSL } from "./figureShaderFace";
import { HAIR_EDGE_GLSL } from "./figureShaderHair";
import { LED_GLSL, LED_SHARED, ledUniforms, type LedUniforms } from "./figureShaderLed";

/** Long (0/1), parting side (±1), volume, fringe (0/1): the hair's shape (figureLook.ts), painted on the scalp too. */
export type HairStyle = readonly [long: number, part: number, volume: number, fringe: number];

export interface Dress {
  skin: string; hair: string; jacket: string; trousers: string; shoe: string; shirt: string; tie: string;
  hasTie: boolean;
  /** A staff ID on a lanyard: everyone wears one. */
  lanyard: string;
  hairStyle: HairStyle;
  /** The digital worker's uniform and LEDs; false for a person. */
  dw: boolean;
}
export interface HeadBox { x: number; y: number; z: number; rx: number; ry: number; rz: number }

const PAINT = /* glsl */ `
varying vec3 vRest;
uniform vec3 uSkin, uHair, uJacket, uTrousers, uShoe, uShirt, uTie, uLanyard, uHeadC, uHeadR;
uniform float uHasTie, uDw, uKindIcon;
uniform vec4 uHairStyle;
/** x: blink (0 open … 1 shut), y: smile, z: brows raised. */
uniform vec3 uFace;

float below(float v, float a) { float w = max(fwidth(v), 1e-4); return 1.0 - smoothstep(a - w, a + w, v); }
float above(float v, float a) { return 1.0 - below(v, a); }
float inside(float v, float a, float b) { return above(v, a) * below(v, b); }
float ellipse(vec2 d, vec2 r) { float q = length(d / r); float w = max(fwidth(q), 1e-3); return 1.0 - smoothstep(1.0 - w, 1.0 + w, q); }
/** 1 at the centre of a soft blob of radii r, 0 beyond: shading, not edges. */
float blob(vec2 d, vec2 r) { return 1.0 - smoothstep(0.0, 1.0, length(d / r)); }
${HAIR_EDGE_GLSL}
// The hair painted on the scalp: the hair mesh's own edge (figureShaderHair.ts), a little inside it, so near by the
// mesh covers it and further off, where that mesh is not drawn, the head still has its hair.
float hairMask(vec3 p) {
  vec3 n = normalize(p - uHeadC);
  float theta = acos(clamp(n.y, -1.0, 1.0));
  float line = hairEdge(atan(n.x, n.z)) - 0.05;
  float w = max(fwidth(theta), 1e-3);
  return 1.0 - smoothstep(line - w, line + w, theta);
}
// Fine hairs past the hair's edge, painted on the skin: the hairline thins out in strands over about 5 mm instead of
// stopping at the rim of the hair's mesh (review 2026-11-08: "a solid helmet").
float hairFuzz(vec3 p) {
  vec3 n = normalize(p - uHeadC);
  float theta = acos(clamp(n.y, -1.0, 1.0));
  float phi = atan(n.x, n.z);
  float u = phi * 70.0 + 2.0 * sin(phi * 13.0);
  float strands = mix(0.55 + 0.45 * sin(u), 0.55, smoothstep(0.5, 1.5, fwidth(u)));
  return (1.0 - smoothstep(hairEdge(phi) - 0.05, hairEdge(phi) + 0.06, theta)) * strands;
}
${LED_GLSL}
${BADGE_GLSL}

/** The face: soft shading, never hard edges, so it reads as a face and not as a painted mask. \`hair\`: hairMask here. */
vec3 figureFace(vec3 p, float hair) {
  vec3 c = uSkin;
  float rx = uHeadR.x; float ry = uHeadR.y;
  vec2 q = vec2(abs(p.x - uHeadC.x), p.y - uHeadC.y);
  float front = smoothstep(0.0, 0.025, p.z - uHeadC.z);
  float smile = uFace.y;
  // Under the jaw and down the neck, in shadow, and warmer there, where skin turns from the light.
  c = mix(c, c * vec3(0.76, 0.66, 0.62), 1.0 - smoothstep(-ry * 1.08, -ry * 0.76, q.y));
  // Warmth on the cheeks, lifted by a smile.
  float cheek = blob(q - vec2(rx * 0.55, -ry * (0.24 - 0.04 * smile)), vec2(rx * 0.42));
  c = mix(c, c * vec3(1.06, 0.9, 0.86), (0.5 + 0.2 * smile) * cheek * front);
  // Eye sockets: soft hollows under the brow (the relief, figureShaderFace.ts, shades them by the room's light; this is
  // the little the light does not); the brow ridge and the cheekbone catch the light beneath and above.
  vec2 e = q - vec2(rx * 0.40, ry * 0.07);
  float socket = blob(e * vec2(1.0, 1.35), vec2(rx * 0.4));
  c = mix(c, c * vec3(0.8, 0.73, 0.71), 0.35 * socket * front);
  float ridge = blob(vec2(0.0, q.y - ry * 0.3), vec2(1.0, ry * 0.07)) * smoothstep(rx * 0.1, rx * 0.5, q.x) * (1.0 - smoothstep(rx * 0.75, rx * 0.95, q.x));
  c = mix(c, c * 1.07, 0.5 * ridge * front);
  float cheekbone = blob((q - vec2(rx * 0.62, -ry * 0.12)) * vec2(1.0, 1.6), vec2(rx * 0.3));
  c = mix(c, c * 1.07, 0.45 * cheekbone * front);
  float temple = smoothstep(rx * 0.7, rx * 1.0, q.x) * smoothstep(-ry * 0.16, -ry * 0.04, q.y) * (1.0 - smoothstep(ry * 0.38, ry * 0.5, q.y));
  c = mix(c, c * 0.88, 0.5 * temple * front);
  // The nose: its shape is the relief's (figureShaderFace.ts); painted here only faint wings, small nostrils and the
  // shadow under it, which is most of what reads of a nose. No hard edge anywhere: a hard one drew a long wedge.
  float side = smoothstep(rx * 0.035, rx * 0.1, q.x) * (1.0 - smoothstep(rx * 0.1, rx * 0.2, q.x)) * smoothstep(-ry * 0.25, -ry * 0.17, q.y) * (1.0 - smoothstep(-ry * 0.12, -ry * 0.04, q.y));
  c = mix(c, c * vec3(0.9, 0.85, 0.83), 0.15 * side * front);
  c = mix(c, c * 1.05, 0.3 * blob(vec2(q.x, q.y + ry * 0.205), vec2(rx * 0.12, ry * 0.07)) * front);
  c = mix(c, c * 0.82, 0.5 * blob(vec2(q.x - rx * 0.12, q.y + ry * 0.255), vec2(rx * 0.07, ry * 0.05)) * front);
  c = mix(c, c * vec3(0.7, 0.6, 0.58), 0.6 * (1.0 - smoothstep(rx * 0.08, rx * 0.17, q.x)) * blob(vec2(0.0, q.y + ry * 0.3), vec2(1.0, ry * 0.035)) * front);
  c = mix(c, c * 0.45, 0.65 * blob(vec2(q.x - rx * 0.075, q.y + ry * 0.285), vec2(rx * 0.04, ry * 0.018)) * front);
  // Brows, in the hair's colour, arched and thick enough to survive distance; raised a little when attentive.
  float bx = e.x / (rx * 0.27);
  float brow = below(abs(bx), 1.0) * below(abs(e.y - ry * (0.205 + 0.045 * uFace.z - 0.05 * bx * bx)), ry * (0.034 - 0.012 * abs(bx)));
  c = mix(c, uHair, 0.9 * brow * front);
  // Eyes with depth: the white shadowed under the upper lid and into the corners, an iris darker at its rim and lit
  // from below, the pupil, a catchlight; the lash line heavier at the outer corner, the lid's crease above, a soft
  // line under the eye. A smile narrows them; a blink closes them.
  vec2 er = vec2(rx * 0.19, ry * 0.058 * (1.0 - 0.3 * smile));
  float eye = ellipse(e, er);
  vec3 ec = vec3(0.76, 0.74, 0.71);
  ec *= mix(1.0, 0.6, smoothstep(-er.y * 0.2, er.y, e.y)) * mix(1.0, 0.78, smoothstep(0.5, 1.0, abs(e.x) / er.x));
  float irisR = rx * 0.115;
  vec3 iris = mix(vec3(0.26, 0.16, 0.09), vec3(0.11, 0.065, 0.04), smoothstep(-irisR, irisR * 0.6, e.y));
  iris = mix(iris, vec3(0.05, 0.03, 0.02), smoothstep(irisR * 0.72, irisR, length(e)));
  ec = mix(ec, iris, ellipse(e, vec2(irisR)));
  ec = mix(ec, vec3(0.012), ellipse(e, vec2(rx * 0.05)));
  ec = mix(ec, vec3(1.0), ellipse(e - vec2(-rx * 0.03, rx * 0.04), vec2(rx * 0.02)));
  c = mix(c, mix(ec, c * 0.86, uFace.x), eye * front);
  float u2 = clamp(e.x * e.x / (er.x * er.x), 0.0, 1.0);
  float lidY = sqrt(er.y * er.y * (1.0 - u2));
  float lidW = ry * 0.012 * (1.0 + 0.7 * smoothstep(0.0, er.x, e.x));
  c = mix(c, uHair * 0.5, 0.95 * below(abs(e.x), er.x * 1.08) * below(abs(e.y - lidY), lidW) * front);
  c = mix(c, c * 0.84, 0.5 * below(abs(e.x), er.x * 1.02) * blob(vec2(0.0, e.y - er.y * 1.9 * (1.0 - 0.45 * u2)), vec2(1.0, ry * 0.014)) * front);
  c = mix(c, c * 0.86, 0.45 * (1.0 - eye) * below(abs(e.x), er.x) * blob(vec2(0.0, e.y + lidY * 1.1 + ry * 0.006), vec2(1.0, ry * 0.012)) * front);
  // Mouth: a dark parting line, the lips around it, a soft shadow under the lower lip; the faintest smile at rest.
  float mx = q.x / (rx * (0.3 + 0.03 * smile));
  float my = q.y + ry * 0.58 - ry * (0.018 + 0.07 * smile) * mx * mx;
  float lips = below(abs(mx), 1.0) * below(abs(my), ry * (0.055 * (1.0 - mx * mx * 0.7)));
  c = mix(c, uSkin * vec3(0.84, 0.66, 0.66), lips * front);
  c = mix(c, vec3(0.13, 0.04, 0.04), below(abs(mx), 0.96) * below(abs(my), ry * 0.0085) * front);
  c = mix(c, c * 0.85, 0.5 * (1.0 - smoothstep(0.6, 1.0, abs(mx))) * blob(vec2(0.0, my + ry * 0.085), vec2(1.0, ry * 0.03)) * front);
  // Hair on the scalp (the hair's mesh is drawn over it close up), thinning into fine hairs past its edge.
  float sheen = 0.9 + 0.2 * smoothstep(0.3, 1.0, normalize(p - uHeadC).y);
  return mix(c, uHair * sheen, max(hair, 0.6 * hairFuzz(p)));
}

/** Metres per screen pixel here: how fine a line or a glyph can be before it is averaged. */
float pixelM(vec3 p) { vec3 f = fwidth(p); return max(max(f.x, f.y), f.z); }

${FACE_GLSL}
${DW_GLSL}

/** A person's clothes: their own jacket, shirt and tie, their staff ID. */
vec3 figurePaint(vec3 p, float depth, out vec3 emit, out float rough, out float skin) {
  // The hair on the scalp, outside any branch (it takes derivatives).
  float hair = hairMask(p);
  if (uDw > 0.5) return dwPaint(p, depth, hair, emit, rough, skin);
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

  // Collar band round the neck, wings either side of the knot, then the jacket's own collar behind it. Round the neck only
  // (final-fix review: out to |x| 0.095 it ran onto the tops of the shoulders, which a bowed head sees edge-on as a pale
  // rod through the jaw).
  float collar = inside(y, 1.47, 1.565) * below(X, 0.068);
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

  // A staff ID on its lanyard: two straps from the collar, down to one card on the breastbone.
  float strapX = mix(0.07, 0.004, smoothstep(1.54, 1.25, y));
  float strap = fr * below(abs(X - strapX), 0.0042) * inside(y, 1.245, 1.54);
  c = mix(c, uLanyard, strap);
  float card = fr * below(X, 0.03) * inside(y, 1.165, 1.25);
  c = mix(c, vec3(0.8, 0.79, 0.74), card);
  c = mix(c, uLanyard, fr * below(X, 0.03) * inside(y, 1.232, 1.25));
  c = mix(c, vec3(0.2, 0.17, 0.15), fr * ellipse(vec2(p.x, y - 1.205), vec2(0.012, 0.016)));
  c = mix(c, vec3(0.38), fr * below(X, 0.022) * below(abs(y - 1.176), 0.0024));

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
  vec3 face = head > 0.0 ? figureFace(p, hair) : uSkin * fingerShade(p);
  float bare = max(head, hand);
  skin = max(head * (1.0 - hair), hand);
  c = mix(c, face, bare);
  r = mix(r, 0.6, bare);
  rough = r;
  return c;
}
`;

/**
 * A soft light from the viewer's side, on figures only. Everyone in this office has a dusk window
 * behind someone's shoulder: without it, a person against the glass goes black and loses their face.
 */
const CAMERA_FILL = "totalEmissiveRadiance += diffuseColor.rgb * 0.24 * max(dot(normal, normalize(vViewPosition)), 0.0);";

/**
 * Skin, lit as skin rather than painted card: it falls off towards its edges, warmer as it turns (light scattered under
 * the skin), and takes a little less of the viewer's fill, which flattened every face to a mask. Before the lights,
 * where the surface normal is known; `figSkin` is how much of the pixel is bare skin.
 */
const SKIN_LIGHT = /* glsl */ `
  float figNdv = max(dot(normal, normalize(vViewPosition)), 0.0);
  vec3 figFall = mix(vec3(0.8, 0.7, 0.66), vec3(1.0), smoothstep(0.0, 0.8, figNdv));
  diffuseColor.rgb = mix(diffuseColor.rgb, vec3(dot(diffuseColor.rgb, vec3(0.3, 0.59, 0.11))), 0.18 * figSkin) * mix(vec3(1.0), figFall, figSkin);
  totalEmissiveRadiance += figSkin * diffuseColor.rgb * vec3(0.05, 0.02, 0.012) * (1.0 - figNdv);
  totalEmissiveRadiance += diffuseColor.rgb * 0.24 * mix(1.0, 0.72, figSkin) * figNdv;`;

/**
 * Fine strands on the hair's mesh (figureLook.ts `hairShell`, attribute \`hairStrand\`: round the head, down from the
 * crown, 1 on hair): thin lines falling from the crown, winding a little, a few brighter, so the hair reads as hair and
 * not as a moulded helmet (review 2026-11-08). They average to the hair's own colour before they are finer than a
 * few pixels, so they never shimmer. Anything else on the material has no such attribute and is left alone.
 */
const STRANDS_VERT = "attribute vec3 hairStrand;\nvarying vec3 vStrand;\n";
const STRANDS_FRAG = /* glsl */ `
  float strandU = vStrand.x * 96.0 + 5.0 * sin(vStrand.x * 7.0 + vStrand.y * 3.0) + vStrand.y * 6.0;
  float strandFine = smoothstep(0.35, 0.9, fwidth(strandU) / 6.2831853);
  float strandLine = 0.5 + 0.5 * sin(strandU) * sin(strandU * 0.37 + 1.7);
  diffuseColor.rgb *= mix(mix(0.8, 1.14, strandLine), 1.0, max(strandFine, 1.0 - step(0.5, vStrand.z)));`;

/** The same fill on what is attached to a figure (hair, ears, glasses), or it would not match the skin; \`strands\`: hair strands too. */
export function withCameraFill(m: THREE.MeshStandardMaterial, strands = false): THREE.MeshStandardMaterial {
  m.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>\n  ${CAMERA_FILL}`);
    if (!strands) return;
    shader.vertexShader = `${STRANDS_VERT}${shader.vertexShader}`.replace("#include <begin_vertex>", "#include <begin_vertex>\n  vStrand = hairStrand;");
    shader.fragmentShader = `varying vec3 vStrand;\n${shader.fragmentShader}`.replace("#include <color_fragment>", `#include <color_fragment>${STRANDS_FRAG}`);
  };
  m.customProgramCacheKey = () => (strands ? "figure-detail-strands-1" : "figure-detail-1");
  return m;
}

const color = (hex: string) => new THREE.Color(hex);

/** What the rig drives on a figure's material: its face (blink, smile, brows), and a digital worker's LEDs (null on a person). */
export interface FigureUniforms { face: { value: THREE.Vector3 }; led: LedUniforms | null }

/**
 * One material per person, one shader program between them all, people and digital workers alike: who they are is
 * only uniforms. Everyone is solid and opaque. `badge`: a digital worker's badge and shoulder icon (figureShaderBadge.ts).
 */
export function bodyMaterial(dress: Dress, head: HeadBox, badge: BadgeText | null = null): THREE.MeshStandardMaterial {
  const m = new THREE.MeshStandardMaterial({ color: "#ffffff", roughness: 0.84, metalness: 0, envMapIntensity: 0.8, transparent: false, opacity: 1 });
  const face = { value: new THREE.Vector3(0, 0, 0) };
  const led = ledUniforms();
  const b = badge ?? { top: "", number: "", icon: 0 };
  const uniforms = {
    uSkin: { value: color(dress.skin) }, uHair: { value: color(dress.hair) }, uJacket: { value: color(dress.jacket) },
    uTrousers: { value: color(dress.trousers) }, uShoe: { value: color(dress.shoe) }, uShirt: { value: color(dress.shirt) },
    uTie: { value: color(dress.tie) }, uLanyard: { value: color(dress.lanyard) },
    uHeadC: { value: new THREE.Vector3(head.x, head.y, head.z) }, uHeadR: { value: new THREE.Vector3(head.rx, head.ry, head.rz) },
    uHasTie: { value: dress.hasTie ? 1 : 0 }, uDw: { value: dress.dw ? 1 : 0 }, uFace: face,
    uHairStyle: { value: new THREE.Vector4(...dress.hairStyle) },
    uBadgeTop: { value: dress.dw ? badgeCodes(b.top) : Array<number>(BADGE_LEN).fill(-1) },
    uBadgeNo: { value: dress.dw ? badgeCodes(b.number) : Array<number>(BADGE_LEN).fill(-1) },
    uRoleIcon: { value: dress.dw ? b.icon : 0 },
    ...led, ...LED_SHARED,
  };
  m.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = `varying vec3 vRest;\n${shader.vertexShader}`.replace("#include <begin_vertex>", "#include <begin_vertex>\n  vRest = position;");
    shader.fragmentShader = `${PAINT}\n${shader.fragmentShader}`
      .replace("#include <color_fragment>", "vec3 figEmit; float figRough; float figSkin; diffuseColor.rgb = figurePaint(vRest, vViewPosition.z, figEmit, figRough, figSkin);")
      .replace("#include <roughnessmap_fragment>", "#include <roughnessmap_fragment>\n  roughnessFactor = figRough;")
      .replace("#include <normal_fragment_maps>", "#include <normal_fragment_maps>\n  normal = figRelief(vRest, -vViewPosition, normal, faceDirection);")
      .replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>\n  totalEmissiveRadiance += figEmit;${SKIN_LIGHT}`);
  };
  m.customProgramCacheKey = () => "figure-body-13";
  const live: FigureUniforms = { face, led: dress.dw ? led : null };
  m.userData.figure = live;
  return m;
}
