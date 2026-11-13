/**
 * A digital worker's uniform, painted per pixel in the figure shader (figureShader.ts; owner design sheet 2026-11-08,
 * review 2026-11-08, r3-2): a tailored silver-grey jacket on the bare mesh, as far as paint can take it: an open neck over a
 * darker top, lapels and their edges, a set-in sleeve seam, side seams, slanted pockets, a slim cuff in its own cloth, and a
 * hem that sits below the waist and is cut away at the front, throwing a shadow on tailored mid-grey trousers; modern shoes
 * on a light sole; a staff badge on a neutral lanyard (figureShaderBadge.ts); a small woven patch on the left shoulder with
 * the role's icon lit in a neutral white; and the status LEDs (figureShaderLed.ts) in their four places: a strip in the
 * collar, a line over each shoulder and down the arm, the "DW//" logo on the left chest, and a line down the back.
 *
 * Two kinds of LED line. The arm lines are fine at every range (`ledFine*`): they never fill a sleeve. Far-off status
 * reads from the compact places: the collar and the back widen in screen space up to their small caps (DW_LED_CAP) and the
 * chest logo grows from a faint bar into a lit plate; every line glows a little brighter there, never past LED_PEAK.
 *
 * Rest-pose landmarks: see figureShader.ts. The arms' axis is y 1.44, z -0.063; a sleeve's angle `aa` is measured round
 * it from its top (+y) towards its front (+z).
 */
import { LED_SURROUND_DARK } from "./figureShaderLed";

/**
 * The arm LED line's angle round the arm, from its top towards its front (rad): down the outer front of a hanging arm
 * near by; far off it moves over the top of the shoulder and the outside of the arm, the side a camera above the floor
 * sees.
 */
const ARM_LINE_RAD = 0.7;
const ARM_LINE_FAR_RAD = 0.3;
/** The role's patch on the left shoulder, on the sleeve head just past its seam: centre (|x|, m), half-size (m) and its angle round the arm (rad from its top, a little to the back). */
const PATCH: readonly [number, number] = [0.238, 0.02];
const ICON_RAD = -0.2;
/** The sleeve's head: the set-in seam where it meets the body (|x|, m). */
const SLEEVE_SEAM_X = 0.208;
/** The slim cuff, in the sleeve's own cloth a shade down (r3-2: a black cuff read heavily), from and to (|x|, m). */
const CUFF: readonly [number, number] = [0.708, 0.736];
/** The jacket's hem (y, m): just over the hips at the sides and back (lower, on a seated figure, it wrapped the hip like shorts), cut away up to the higher value at the centre front. */
const HEM: readonly [number, number] = [0.955, 0.995];
/** Where the neck opens: the V's point, its half-width at the collar's top (m). */
const NECK_V: readonly [number, number] = [1.395, 0.036];
/** The lapel: its bottom (y, m) and its width beyond the V (m). */
const LAPEL: readonly [number, number] = [1.285, 0.034];
/** The icon's size against roleIcon's own (about 10 mm): about 27 mm across. */
const ICON_SCALE = 1.3;
/** The stand collar, from its seam to its top (y, m), and how far round the neck it reaches (|x|, m). */
const COLLAR: readonly [number, number, number] = [1.466, 1.534, 0.1];
/** The staff card: half-width, bottom and top (m): 80 × 120 mm, its top band 27 mm, high on the breastbone. */
const CARD: readonly [number, number, number] = [0.04, 1.225, 1.345];
/** The logo's dark plate on the left chest: centre x, y and half-size (m), clear of the lanyard. */
const PLATE: readonly [number, number, number, number] = [0.1, 1.411, 0.046, 0.0175];
/** Half the width of a lanyard strap (m): 12 mm of ribbon. */
const STRAP_HALF_M = 0.006;
/**
 * The compact LED places' caps (half-width, m) far off: enough to hold a status at the default camera, well inside their
 * part of the uniform (r3-2: the collar's strip at the collar's whole height, with its channel, read as a blob). The arm
 * lines have no cap here: they are fine at every range (figureShaderLed.ts LED_FINE_*).
 */
export const DW_LED_CAP = { collar: 0.02, back: 0.024 } as const;

const n = (v: number) => v.toFixed(4);

export const DW_GLSL = /* glsl */ `
float sdBox(vec2 p, vec2 b, float r) { vec2 d = abs(p) - b + r; return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0) - r; }

/**
 * "DW//", the chest logo: 22 mm tall bold strokes, the slashes leaning well over so they never read as ones; averaged
 * to a soft lit bar (its ink's share of the box) when its strokes are finer than a pixel.
 */
float dwLogo(vec2 q, float px, float far) {
  q /= 1.1;
  px /= 1.1;
  float H = 0.02;
  float d = sdSeg(q, vec2(0.0, 0.0), vec2(0.0, H));
  d = min(d, sdSeg(q, vec2(0.0, H), vec2(0.006, H)));
  d = min(d, sdSeg(q, vec2(0.0, 0.0), vec2(0.006, 0.0)));
  vec2 dq = (q - vec2(0.006, H * 0.5)) / vec2(0.008, H * 0.5);
  d = min(d, q.x >= 0.006 ? abs(length(dq) - 1.0) * 0.008 : 1.0);
  d = min(d, sdSeg(q, vec2(0.02, H), vec2(0.025, 0.0)));
  d = min(d, sdSeg(q, vec2(0.025, 0.0), vec2(0.03, H * 0.62)));
  d = min(d, sdSeg(q, vec2(0.03, H * 0.62), vec2(0.035, 0.0)));
  d = min(d, sdSeg(q, vec2(0.035, 0.0), vec2(0.04, H)));
  d = min(d, sdSeg(q, vec2(0.046, 0.0), vec2(0.056, H)));
  d = min(d, sdSeg(q, vec2(0.058, 0.0), vec2(0.068, H)));
  float sw = 0.002;
  float a = max(px * 0.5, 1e-5);
  float sharp = 1.0 - smoothstep(sw - a, sw + a, d);
  // Near by a faint bar under the glyphs' last sharpness; far off the logo is the chest's compact status light.
  float bar = mix(0.38, 0.95, far) * (1.0 - smoothstep(0.0, a * 2.0, max(abs(q.x - 0.034) - 0.034, abs(q.y - H * 0.5) - H * 0.5)));
  return mix(sharp, bar, smoothstep(sw * 1.2, sw * 3.0, px));
}

/** A digital worker's uniform, badge, shoulder patch and LEDs. \`skin\`: how much of this pixel is bare skin (face, neck, hands). */
vec3 dwPaint(vec3 p, float depth, float hair, out vec3 emit, out float rough, out float skin) {
  float X = abs(p.x);
  float y = p.y;
  float fr = step(-0.05, p.z);
  // The surface's own pixel (glyphs and the logo average by it) and the screen's (lines widen by it, figureShaderLed.ts).
  float px = pixelM(p);
  float spx = screenPx(depth);
  float far = ledFar(spx);
  bool arm = X > 0.208 && y > 1.3;
  vec2 ad = vec2(y - 1.44, p.z + 0.063);
  float aa = atan(ad.y, ad.x);
  float ar = length(ad);
  float onArm = arm ? 1.0 : 0.0;
  // Stitching and fine seams: only where they are more than a pixel or so (averaged away before they can shimmer).
  float fine = 1.0 - smoothstep(0.003, 0.009, px);
  float hem = ${n(HEM[0])} + fr * ${n(HEM[1] - HEM[0])} * (1.0 - smoothstep(0.012, 0.085, X));
  float neckV = mix(0.0035, ${n(NECK_V[1])}, smoothstep(${n(NECK_V[0])}, ${n(COLLAR[1])}, y));

  // ── The jacket: tailored, silver-grey ──
  vec3 c = uJacket;
  float r = 0.62;
  float torso = inside(y, hem, 1.47) * below(X, 0.3) * (1.0 - onArm);
  // The cloth turns away towards the flanks and under the sleeves; a little shadow where the elbow bends.
  c *= mix(1.0, 0.86, smoothstep(0.09, 0.2, X) * torso);
  c *= mix(1.0, 0.86, onArm * (1.0 - smoothstep(-0.8, 0.2, ad.x / max(ar, 1e-4))));
  float elbow = (X - 0.47) / 0.025;
  c *= 1.0 - 0.07 * onArm * exp(-elbow * elbow);
  // A fine twill, close up only (averaged away before it can shimmer).
  float twill = sin((p.x * 0.6 + y + p.z * 0.6) * 2400.0);
  c *= 1.0 + 0.025 * twill * (1.0 - smoothstep(0.0005, 0.0012, px));
  // A yoke seam across the shoulder blades.
  c = mix(c, c * 0.8, (1.0 - fr) * below(abs(y - 1.405), 0.0012) * below(X, 0.17) * (1.0 - onArm));
  // The front zip, from the hem to the top of the collar, and its pull at the collar's seam.
  float zipY = inside(y, ${n(HEM[1])}, ${n(NECK_V[0])});
  c = mix(c, c * 0.5, fr * below(X, 0.002) * zipY);
  c = mix(c, c * 0.78, fr * fine * below(abs(X - 0.008), 0.0007) * zipY);
  // Soft folds: down the front below the chest, round the sleeves; a tube of cloth is never one flat shade.
  c *= 1.0 + 0.035 * torso * fr * sin(p.x * 55.0 + 1.3) * (1.0 - smoothstep(1.15, 1.32, y));
  // Two zipped hip pockets, slanted, as a tailored jacket has; and a hem band at the waist.
  float pocketD = y - 1.045 - (X - 0.12) * 0.45;
  c = mix(c, c * 0.62, fr * torso * below(abs(pocketD), 0.0011) * inside(X, 0.075, 0.165));
  // The jacket's hem: a turned band a shade down, a stitch line over it.
  c = mix(c, c * 0.84, torso * below(y, hem + 0.014));
  c = mix(c, c * 0.72, torso * fine * below(abs(y - hem - 0.018), 0.0008));
  // The side seams under the arms, and the sleeve set into the shoulder.
  c = mix(c, c * 0.8, torso * fine * below(abs(X - 0.172), 0.0012));
  c = mix(c, c * 0.68, below(abs(X - ${n(SLEEVE_SEAM_X)}), 0.002) * above(y, 1.34));
  c *= 1.0 + 0.025 * onArm * sin(aa * 2.0 + X * 22.0);
  // The stand collar: the jacket's own cloth, a seam where it is set on, a folded top edge in the cloth's own shade (a
  // graphite edge read as a black ring round the neck, review led-2).
  // The neck opens in a V over a darker top (in the jacket's own hue: a near-black V and the straps read as one dark shape); below it the lapels lie either side, a shade down, their outer edge in shadow.
  float opened = fr * below(X, neckV) * inside(y, ${n(NECK_V[0])}, ${n(COLLAR[1] + 0.002)});
  float collar = inside(y, ${n(COLLAR[0])}, ${n(COLLAR[1])}) * below(X, ${n(COLLAR[2])}) * (1.0 - opened);
  float lapelW = ${n(LAPEL[1])} * smoothstep(${n(LAPEL[0])}, ${n(LAPEL[0] + 0.09)}, y);
  float lapel = fr * inside(X, neckV, neckV + lapelW) * inside(y, ${n(LAPEL[0])}, ${n(COLLAR[0])});
  c = mix(c, c * 0.9, lapel);
  c = mix(c, c * 0.62, fr * below(abs(X - neckV - lapelW), 0.0016) * inside(y, ${n(LAPEL[0] + 0.02)}, ${n(COLLAR[0])}));
  c = mix(c, c * 0.72, fr * fine * below(abs(y - 1.418 - (X - neckV) * 0.3), 0.0014) * inside(X, neckV + lapelW * 0.4, neckV + lapelW));
  c = mix(c, uJacket * 0.9, collar);
  c = mix(c, uJacket * 0.8, collar * below(abs(y - ${n(COLLAR[1] - 0.0015)}), 0.0012));
  c = mix(c, uJacket * 0.7, below(abs(y - ${n(COLLAR[0])}), 0.0012) * below(X, ${n(COLLAR[2])}));
  // The top under the jacket, in the V, and the zip's pull at the V's point.
  c = mix(c, uJacket * 0.38, opened);
  c = mix(c, uJacket * 0.3, fr * below(abs(X - neckV), 0.0014) * inside(y, ${n(NECK_V[0])}, ${n(COLLAR[1])}));
  float pull = fr * below(X, 0.004) * inside(y, ${n(NECK_V[0] - 0.022)}, ${n(NECK_V[0])});
  c = mix(c, vec3(0.62, 0.64, 0.67), pull);
  r = mix(r, 0.3, pull);

  // Sleeves: a slim cuff in the sleeve's own cloth, a seam, then the hand.
  float cuff = inside(X, ${n(CUFF[0])}, ${n(CUFF[1])});
  c = mix(c, uJacket * 0.74, cuff);
  c = mix(c, uJacket * 0.5, below(abs(X - ${n(CUFF[0])}), 0.0016));
  float hand = above(X, ${n(CUFF[1])});

  // ── The role's patch on the left shoulder, its icon lit in a neutral white ──
  // Woven in the jacket's own grey, a shade down, not a black band; further off it melts into the cloth. Printed and lit;
  // computed everywhere and masked (derivatives must not sit in a branch).
  vec2 patchUv = vec2(X - ${n(PATCH[0])}, (aa - (${n(ICON_RAD)})) * ar);
  float patchD = sdBox(patchUv, vec2(${n(PATCH[1])}), 0.005);
  float patchMask = onArm * step(0.0, p.x) * (1.0 - smoothstep(-px, px, patchD));
  float patchFar = smoothstep(0.003, 0.008, px);
  c = mix(c, mix(uJacket * 0.5, c * 0.92, patchFar), patchMask);
  c = mix(c, uJacket * 0.85, patchMask * (1.0 - patchFar) * (1.0 - smoothstep(0.0, max(px, 0.0008), abs(patchD + 0.0012))));
  r = mix(r, 0.72, patchMask);
  float icon = patchMask * step(0.5, uRoleIcon) * step(0.5, uKindIcon) * roleIcon(patchUv / ${ICON_SCALE.toFixed(2)}, px / ${ICON_SCALE.toFixed(2)});
  c = mix(c, vec3(0.82, 0.85, 0.9), icon);

  // ── Trousers and shoes ──
  // Tailored, not tights: a pressed crease, a side seam, and the shadow the jacket's hem throws on them.
  float legs = below(y, hem) * below(X, 0.3);
  vec3 tr = uTrousers;
  tr = mix(tr, tr * 1.3, fr * below(abs(X - 0.09), 0.003) * inside(y, 0.15, 0.82));
  tr *= mix(1.0, 0.88, smoothstep(0.03, 0.09, abs(X - 0.09)));
  tr = mix(tr, tr * 0.78, fine * below(abs(abs(X - 0.09) - 0.058), 0.0012));
  tr *= mix(0.62, 1.0, smoothstep(0.0, 0.03, hem - y));
  c = mix(c, tr, legs);
  r = mix(r, 0.8, legs);
  float shoe = below(y, 0.118);
  c = mix(c, uShoe, shoe);
  r = mix(r, 0.4, shoe);
  c = mix(c, vec3(0.84, 0.83, 0.8), below(y, 0.028));

  // ── The staff badge on its neutral lanyard: two straps from the collar down to one card high on the breastbone, above
  // the forearms of someone typing and clear of the logo ──
  // Real straps, not stripes (final-look review): 12 mm of woven ribbon, lit along its upper edge and darker along its lower
  // one, a centre weave, and the soft shadow it casts on the jacket beside it; they run up over the collar's edge.
  float strapX = mix(${n(CARD[0] - 0.01)}, 0.052, smoothstep(${n(CARD[2])}, ${n(COLLAR[0] + 0.02)}, y));
  float sx = X - strapX;
  float strapY = inside(y, ${n(CARD[2] - 0.005)}, ${n(COLLAR[0] + 0.022)});
  float strap = fr * below(abs(sx), ${n(STRAP_HALF_M)}) * strapY;
  float strapShadow = fr * strapY * (1.0 - below(abs(sx), ${n(STRAP_HALF_M)})) * exp(-pow(max(abs(sx - 0.0025) - ${n(STRAP_HALF_M)}, 0.0) / 0.0035, 2.0));
  c *= 1.0 - 0.2 * strapShadow * (1.0 - collar * 0.5);
  float across = sx / ${n(STRAP_HALF_M)};
  vec3 ribbon = uLanyard * (0.86 + 0.22 * smoothstep(0.2, 0.95, -across * sign(p.x + 1e-6)) - 0.2 * smoothstep(0.55, 1.0, across * sign(p.x + 1e-6)));
  ribbon *= 1.0 - 0.12 * below(abs(sx), 0.0007) * (1.0 - smoothstep(0.0005, 0.0012, px));
  c = mix(c, ribbon, strap);
  r = mix(r, 0.66, strap);
  float clip = fr * below(X, 0.009) * inside(y, ${n(CARD[2] - 0.007)}, ${n(CARD[2] + 0.008)});
  c = mix(c, vec3(0.55, 0.57, 0.6), clip);
  float card = fr * below(X, ${n(CARD[0])}) * inside(y, ${n(CARD[1])}, ${n(CARD[2])}) * (1.0 - clip);
  float cardBand = card * above(y, ${n(CARD[2] - 0.027)});
  c = mix(c, vec3(0.9, 0.91, 0.92), card);
  c = mix(c, vec3(0.6, 0.62, 0.65), card * (1.0 - below(X, ${n(CARD[0] - 0.0015)}) * inside(y, ${n(CARD[1] + 0.0015)}, ${n(CARD[2] - 0.0015)})));
  c = mix(c, uLanyard, cardBand);
  c = mix(c, vec3(0.94, 0.95, 0.97), cardBand * step(0.5, uKindIcon) * roleIcon(vec2(p.x, y - ${n(CARD[2] - 0.0135)}) * 1.45, px * 1.45));
  c = mix(c, vec3(0.06, 0.08, 0.16), card * (1.0 - cardBand) * badgeText(vec2(p.x, y - ${n((CARD[1] + CARD[2] - 0.027) / 2)}), px));
  r = mix(r, 0.35, card);

  // ── Skin: the face (with its hair) above the collar, and the hands ──
  float head = above(y, ${n(COLLAR[1])});
  vec3 face = head > 0.0 ? figureFace(p, hair) : uSkin * fingerShade(p);
  float bare = max(head, hand);
  skin = max(head * (1.0 - hair), hand);

  // ── LEDs ──
  // The collar strip runs all the way round the collar (from behind, over a chair back, it is what shows), parted at the
  // open neck; far off it grows up to its cap. Collar, back and logo carry the status across the floor; the arm lines stay fine.
  float collarEnd = collar * (1.0 - fr * below(X, neckV + 0.003)) * (1.0 - smoothstep(0.092, 0.1, X));
  float collarD = y - ${n((COLLAR[0] + COLLAR[1]) / 2)};
  float armMask = inside(X, 0.105, 0.69) * above(y, 1.36) * (1.0 - collar) * (1.0 - opened) * (1.0 - patchMask);
  float armD = (aa - mix(${n(ARM_LINE_RAD)}, ${n(ARM_LINE_FAR_RAD)}, far)) * ar;
  float backMask = (1.0 - fr) * inside(y, hem + 0.05, ${n(COLLAR[0] - 0.004)});
  float collarLed = ledLine(collarD, 0.004, spx, ${n(DW_LED_CAP.collar)}) * collarEnd;
  float armLed = ledFine(armD, 0.0032, spx) * armMask;
  float backLed = ledLine(p.x, 0.0038, spx, ${n(DW_LED_CAP.back)}) * backMask;
  float gCollar = ledGain(X, far);
  float gArm = uLed.z * ledGain(X - 0.105, far);
  float gBack = ledGain(1.46 - y, far);
  // The logo, on its dark plate, high on the left chest.
  // The logo's plate: a graphite patch in the jacket's own grey with a fine light bevel, not a black patch; further off,
  // where the plate is a few pixels, it melts into the cloth's darker tone and the logo reads as its own soft light
  // (final-look review: "the chest logo reads as a black patch with a green border").
  float plateD = sdBox(vec2(p.x - ${n(PLATE[0])}, y - ${n(PLATE[1])}), vec2(${n(PLATE[2])}, ${n(PLATE[3])}), 0.006);
  float plate = fr * step(0.0, p.x) * (1.0 - smoothstep(-px, px, plateD));
  float logo = plate * dwLogo(vec2(p.x - ${n(PLATE[0] - 0.0374)}, y - ${n(PLATE[1] - 0.011)}), px, far);
  float plateFar = smoothstep(0.0015, 0.004, px);
  c = mix(c, mix(uJacket * 0.3, c * 0.72, plateFar), plate);
  c = mix(c, uJacket * 0.75, plate * (1.0 - plateFar) * (1.0 - smoothstep(0.0, max(px, 0.0008), abs(plateD + 0.0008))));
  r = mix(r, 0.4, plate);
  float housing = clamp(collarLed + armLed + backLed, 0.0, 1.0) * (1.0 - bare);
  // The dark channel the lines run in (figureShaderLed.ts LED_SURROUND_*): the lit colour on a dark ground, at every range.
  float channel = clamp(ledSurround(collarD, 0.004, spx, ${n(DW_LED_CAP.collar)}) * collarEnd + ledFineSurround(armD, 0.0032, spx) * armMask
    + ledSurround(p.x, 0.0038, spx, ${n(DW_LED_CAP.back)}) * backMask, 0.0, 1.0) * (1.0 - bare);
  float body = uLed.y * (collarLed * gCollar + armLed * gArm + backLed * gBack + logo * ledGlow());
  float core = max(max(ledCore(collarD, 0.004, spx, ${n(DW_LED_CAP.collar)}) * collarLed, ledFineCore(armD, 0.0032, spx) * armLed), ledCore(p.x, 0.0038, spx, ${n(DW_LED_CAP.back)}) * backLed);
  float halo = uLed.y * (ledHalo(collarD, 0.004, spx, ${n(DW_LED_CAP.collar)}) * collarEnd * gCollar + ledFineHalo(armD, 0.0032, spx, far) * armMask * gArm
    + ledHalo(p.x, 0.0038, spx, ${n(DW_LED_CAP.back)}) * backMask * gBack) * (1.0 - plate);
  emit = ledLight(body, core, halo, far) * (1.0 - bare) + vec3(0.36, 0.38, 0.42) * icon;
  // Under the light, the LED's own dark channel, tinted by its colour: in the trough of a pulse a line reads as a dim
  // light, never as a black seam (review 2026-11-08).
  vec3 dark = vec3(0.05, 0.055, 0.065) + uLedColor * 0.12;
  c = mix(c, dark, max(housing * 0.85, channel * ${LED_SURROUND_DARK.toFixed(2)}));
  c = mix(c, face, bare);
  rough = mix(r, 0.6, bare);
  return c;
}
`;
