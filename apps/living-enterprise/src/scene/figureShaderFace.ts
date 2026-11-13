/**
 * The relief the mannequin's head does not have (review 2026-11-08: "the face is flat … painted eyes"; led-2). The
 * head of public/models/worker.glb is a smooth ovoid of a few hundred vertices with no nose, brow or lips, so close up
 * a face painted on it reads as a mask. Here the face gets a small height field in the rest pose (metres, a few
 * millimetres at most): a nose bridge and tip, the brow ridge over eye sockets, the eyeballs in them, cheekbones,
 * lips and chin. It moves only the shading normal, by the height's slope on screen (Mikkelsen's bump mapping of an
 * unparametrised surface, with no texture), so the face takes the room's light from its own direction: the underside
 * of the nose and the sockets fall into shade, the brow and the cheekbones catch the light. The outline is still the
 * mesh's own; that is the limit (see the led-2 handoff).
 *
 * It fades out by the time the face is a few dozen pixels tall, where the slopes would be finer than a pixel and only
 * shimmer. Same program for everyone, people and digital workers; no geometry, no draw call.
 *
 * Also the contact shade between the fingers: the mesh's fingers are separate but touch, and under one skin colour the
 * hand read as a mitten.
 */

/** Finger gaps in the rest pose (z, m, after figureLook.ts tailors the hand), from the index to the pinky. */
const FINGER_GAPS = [-0.0525, -0.0705, -0.088] as const;
/** Where the fingers start along the arm (|x|, m) and the two knuckle creases. */
const FINGERS_X = 0.815;
const KNUCKLES_X = [0.855, 0.877] as const;

export const FACE_GLSL = /* glsl */ `
float figG(vec2 d, vec2 r) { vec2 u = d / r; return exp(-dot(u, u)); }
/** The face's height over the mesh (m) at rest-pose point p: 0 off the face. */
float faceRelief(vec3 p) {
  vec2 q = vec2(abs(p.x - uHeadC.x), p.y - uHeadC.y);
  float rx = uHeadR.x; float ry = uHeadR.y;
  float front = smoothstep(0.0, 0.04, p.z - uHeadC.z);
  if (front <= 0.0 || q.y > ry * 0.5 || q.y < -ry * 0.95 || q.x > rx) return 0.0;
  float h = 0.0;
  // The nose: a narrow bridge growing from between the eyes to a rounded tip, small wings, a little recess under it.
  float t = clamp((ry * 0.04 - q.y) / (ry * 0.24), 0.0, 1.0);
  h += mix(0.0015, 0.0045, t) * exp(-pow(q.x / (rx * mix(0.06, 0.1, t)), 2.0)) * smoothstep(-ry * 0.24, -ry * 0.19, q.y) * (1.0 - smoothstep(ry * 0.02, ry * 0.08, q.y));
  h += 0.005 * figG(q - vec2(0.0, -ry * 0.205), vec2(rx * 0.11, ry * 0.06));
  h += 0.0022 * figG(q - vec2(rx * 0.12, -ry * 0.235), vec2(rx * 0.06, ry * 0.04));
  h -= 0.0015 * figG(q - vec2(0.0, -ry * 0.29), vec2(rx * 0.12, ry * 0.025));
  // The brow ridge over the sockets, the eyeball in each, the cheekbones under them.
  h += 0.0045 * figG(q - vec2(rx * 0.38, ry * 0.2), vec2(rx * 0.36, ry * 0.06));
  h -= 0.0065 * figG(q - vec2(rx * 0.4, ry * 0.07), vec2(rx * 0.26, ry * 0.09));
  h += 0.0035 * figG(q - vec2(rx * 0.4, ry * 0.07), vec2(rx * 0.17, ry * 0.05));
  h += 0.0035 * figG(q - vec2(rx * 0.62, -ry * 0.13), vec2(rx * 0.24, ry * 0.1));
  // Lips, the parting between them, the groove under the lower lip, the chin.
  h += 0.0022 * figG(q - vec2(0.0, -ry * 0.55), vec2(rx * 0.3, ry * 0.035));
  h += 0.0028 * figG(q - vec2(0.0, -ry * 0.615), vec2(rx * 0.26, ry * 0.04));
  h -= 0.0016 * figG(q - vec2(0.0, -ry * 0.583), vec2(rx * 0.3, ry * 0.012));
  h -= 0.0016 * figG(q - vec2(0.0, -ry * 0.69), vec2(rx * 0.2, ry * 0.03));
  h += 0.0035 * figG(q - vec2(0.0, -ry * 0.8), vec2(rx * 0.24, ry * 0.08));
  return h * front;
}
/**
 * The shading normal bent by the face's relief. \`pos\`: the view-space position, \`n\`: the view-space normal, \`fd\`:
 * the face direction. Called in uniform control flow (it takes derivatives).
 */
vec3 figRelief(vec3 p, vec3 pos, vec3 n, float fd) {
  float h = faceRelief(p) * (1.0 - smoothstep(0.0015, 0.004, pixelM(p)));
  vec2 dh = vec2(dFdx(h), dFdy(h));
  vec3 sx = dFdx(pos); vec3 sy = dFdy(pos);
  vec3 r1 = cross(sy, n); vec3 r2 = cross(n, sx);
  float det = dot(sx, r1) * fd;
  if (abs(det) < 1e-14 || (dh.x == 0.0 && dh.y == 0.0)) return n;
  return normalize(abs(det) * n - sign(det) * (dh.x * r1 + dh.y * r2));
}
/** The skin of a hand, shaded where two fingers meet and over the knuckles. */
float fingerShade(vec3 p) {
  float X = abs(p.x);
  float on = smoothstep(${FINGERS_X.toFixed(3)}, ${(FINGERS_X + 0.015).toFixed(3)}, X);
  float gap = 0.0;
${FINGER_GAPS.map((z) => `  gap = max(gap, exp(-pow((p.z - (${z.toFixed(4)})) / 0.0022, 2.0)));`).join("\n")}
  float knuckle = 0.0;
${KNUCKLES_X.map((x) => `  knuckle = max(knuckle, exp(-pow((X - ${x.toFixed(3)}) / 0.0016, 2.0)));`).join("\n")}
  return 1.0 - on * (0.42 * gap + 0.12 * knuckle * step(1.436, p.y));
}
`;
