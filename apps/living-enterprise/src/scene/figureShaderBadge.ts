/**
 * The staff badge on a digital worker's lanyard (owner design sheet 2026-11-08: "a staff badge on a lanyard reading
 * its id such as DW-001"), and its role icon. The badge is printed in the shader in a 5×5 pixel font (no texture, no
 * extra draw call), dark ink on a white card large enough to read in a close-up: "DW" on top and the staff number under
 * it ("001"; none in Live Mode, which has no such number), the role icon in the graphite band at the top of the card. The
 * same icon is lit on a woven patch on the left shoulder (figureShaderDw.ts): a four-point spark for an AI worker, a
 * cog for an automation worker, three joined nodes for a coordinator; none when the role is not known. All per-figure
 * uniforms.
 */
import type { DwRole } from "./figureProfileRole";

/** Rows top to bottom, five columns each ("1" = ink). Five columns, so a W is a W and never an H. */
const FONT: Record<string, readonly [string, string, string, string, string]> = {
  "0": ["01110", "10011", "10101", "11001", "01110"], "1": ["00100", "01100", "00100", "00100", "01110"],
  "2": ["11110", "00001", "01110", "10000", "11111"], "3": ["11110", "00001", "00110", "00001", "11110"],
  "4": ["10010", "10010", "11111", "00010", "00010"], "5": ["11111", "10000", "11110", "00001", "11110"],
  "6": ["01110", "10000", "11110", "10001", "01110"], "7": ["11111", "00001", "00010", "00100", "00100"],
  "8": ["01110", "10001", "01110", "10001", "01110"], "9": ["01110", "10001", "01111", "00001", "01110"],
  D: ["11110", "10001", "10001", "10001", "11110"], W: ["10001", "10001", "10101", "10101", "01010"],
};
const COLS = 5;
export const BADGE_CHARS = Object.keys(FONT);
/** Characters per badge line. */
export const BADGE_LEN = 3;

/** Each glyph as 25 bits: bit (row × 5 + column), row 0 at the top, column 0 on the left. */
export const GLYPH_BITS: readonly number[] = BADGE_CHARS.map((ch) => FONT[ch].reduce((bits, row, r) => bits | [...row].reduce((b, v, c) => b | (v === "1" ? 1 << (r * COLS + c) : 0), 0), 0));

/** PURE: a line as glyph indices, centred and padded with -1 (blank). Fails loudly on a character the font does not have, or a line too long. */
export function badgeCodes(text: string): number[] {
  if (text.length > BADGE_LEN) throw new Error(`badge: "${text}" is longer than ${BADGE_LEN}`);
  const lead = Math.floor((BADGE_LEN - text.length) / 2);
  return Array.from({ length: BADGE_LEN }, (_, i) => {
    const ch = text[i - lead];
    if (ch === undefined || ch === " ") return -1;
    const g = BADGE_CHARS.indexOf(ch);
    if (g < 0) throw new Error(`badge: no glyph for "${ch}"`);
    return g;
  });
}

/**
 * One glyph pixel on the card (m): 4.2 mm, so "DW" over "001" is 71 mm across on an 80 × 120 mm card, readable in a
 * close-up and from a couple of metres; the lines' centres (m from the text area's centre, "DW" above the number).
 */
export const GLYPH_U_M = 0.0042;
const LINE_Y = ["0.0140", "-0.0145"] as const;

/** The role icon's index in the shader: 0 none. A kind not known (Live) wears none: no role is claimed. */
export const ROLE_ICON: Record<DwRole, number> = { ai: 1, automation: 2, coordinator: 3, unknown: 0 };

export interface BadgeText { top: string; number: string; icon: number }

/** PURE: what the badge reads and which icon it and the shoulder wear. No number is made up: none ⇒ "DW" alone. */
export function badgeOf(role: DwRole | null, staffNo: string | null): BadgeText {
  const number = staffNo ? /^DW-(\d+)$/.exec(staffNo)?.[1] : "";
  if (number === undefined) throw new Error(`badge: "${staffNo}" is not a staff number`);
  return { top: "DW", number, icon: role ? ROLE_ICON[role] : 0 };
}

/**
 * `badgeText(p, px)`: ink of the badge at card point p (metres from the card's centre), 0..1, averaged to a grey where
 * a glyph pixel is smaller than a screen pixel (`px`, metres) so far away it never shimmers.
 * `roleIcon(uv, px)`: ink of the role icon at uv (metres from its centre), about 10 mm across.
 */
export const BADGE_GLSL = /* glsl */ `
const int GLYPHS[${GLYPH_BITS.length}] = int[](${GLYPH_BITS.join(", ")});
uniform float uBadgeTop[${BADGE_LEN}];
uniform float uBadgeNo[${BADGE_LEN}];
uniform float uRoleIcon;
const float GLYPH_U = ${GLYPH_U_M};
float glyphInk(int g, vec2 c) {
  if (g < 0 || c.x < 0.0 || c.y < 0.0 || c.x >= 5.0 || c.y >= 5.0) return 0.0;
  int bit = (4 - int(c.y)) * 5 + int(c.x);
  return float((GLYPHS[g] >> bit) & 1);
}
float badgeLine(vec2 p, float which) {
  // Cells of six glyph pixels (five of ink, one of space), the ink centred on the card.
  vec2 c = (p + vec2(${(BADGE_LEN * 3 - 0.5).toFixed(1)} * GLYPH_U, 2.5 * GLYPH_U)) / GLYPH_U;
  if (c.x < 0.0 || c.x >= ${BADGE_LEN * 6}.0 || c.y < 0.0 || c.y >= 5.0) return 0.0;
  int i = int(c.x / 6.0);
  float g = which < 0.5 ? uBadgeTop[i] : uBadgeNo[i];
  return glyphInk(int(floor(g + 0.5)), vec2(mod(c.x, 6.0), c.y));
}
float badgeText(vec2 p, float px) {
  float ink = badgeLine(p - vec2(0.0, ${LINE_Y[0]}), 0.0) + badgeLine(p - vec2(0.0, ${LINE_Y[1]}), 1.0);
  float grey = 0.3 * step(abs(p.x), ${(BADGE_LEN * 3 * GLYPH_U_M).toFixed(4)}) * (step(abs(p.y - ${LINE_Y[0]}), ${(2.5 * GLYPH_U_M).toFixed(4)}) + step(abs(p.y - ${LINE_Y[1]}), ${(2.5 * GLYPH_U_M).toFixed(4)}));
  // Sharp until a glyph pixel is under about two thirds of a screen pixel: a card seen at an angle (its pixel the larger
  // of the two directions) still reads in a close-up.
  return mix(ink, grey, smoothstep(GLYPH_U * 0.8, GLYPH_U * 1.5, px));
}
float sdSeg(vec2 p, vec2 a, vec2 b) { vec2 pa = p - a, ba = b - a; float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0); return length(pa - ba * h); }
float roleIcon(vec2 uv, float px) {
  float aa = max(px, 1e-4);
  float d = 1.0;
  if (uRoleIcon > 2.5) {
    // Coordinator: three nodes round a hub, joined to it.
    vec2 n0 = vec2(0.0, 0.0085), n1 = vec2(-0.0074, -0.0043), n2 = vec2(0.0074, -0.0043);
    d = min(min(length(uv - n0), length(uv - n1)), length(uv - n2)) - 0.0028;
    d = min(d, length(uv) - 0.0022);
    d = min(d, min(min(sdSeg(uv, vec2(0.0), n0), sdSeg(uv, vec2(0.0), n1)), sdSeg(uv, vec2(0.0), n2)) - 0.0008);
  } else if (uRoleIcon > 1.5) {
    // Automation: a cog, eight teeth round a hole.
    float a = atan(uv.y, uv.x);
    float teeth = smoothstep(0.35, 0.65, abs(fract(a * 8.0 / 6.2831853) - 0.5) * 2.0);
    float r = length(uv);
    d = max(r - (0.0078 + 0.0022 * teeth), 0.0034 - r);
  } else if (uRoleIcon > 0.5) {
    // AI: a four-point spark.
    vec2 q = abs(uv) / 0.0105;
    d = (sqrt(q.x) + sqrt(q.y) - 1.0) * 0.0105 * 0.5;
  }
  return uRoleIcon < 0.5 ? 0.0 : 1.0 - smoothstep(-aa * 0.5, aa * 0.5, d);
}
`;
