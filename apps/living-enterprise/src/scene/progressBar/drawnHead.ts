/**
 * Where a figure draws its head right now, in plan: the bar sits a few pixels over it, so close up (walk mode, a
 * close-up) it must follow the head the figure actually draws, which leans and turns as the person types, looks
 * round or reacts. The markers' one anchor (liveAnchor) places a seated head at a fixed lean, 5 to 15 cm off that
 * (measured on the hero mission): invisible under a name tag a third of a metre up, but a bar's width off its owner
 * at arm's length. Height and everything else still come from liveAnchor.
 *
 * The head joint is the rigged model's `DEF-head` bone (Quaternius UAL, public/models/worker.glb) or the procedural
 * figure's `avatar-head` group (WorkerAvatar.tsx), found once under the figure's `worker-<id>` group and found again
 * when that figure is rebuilt. Read from last frame's world matrix: no matrix is recomputed here.
 */
import * as THREE from "three";

const HEAD_JOINT = /^(DEF-head|avatar-head)$/;

interface Entry { group: THREE.Object3D; joint: THREE.Object3D | null }
const cache = new Map<string, Entry>();

function under(o: THREE.Object3D, root: THREE.Object3D): boolean {
  for (let x: THREE.Object3D | null = o; x; x = x.parent) if (x === root) return true;
  return false;
}

/** One walk of the scene for every figure whose entry is missing or stale. */
function refresh(scene: THREE.Object3D): void {
  scene.traverse((o) => {
    if (!o.name.startsWith("worker-")) return;
    const id = o.name.slice("worker-".length);
    const hit = cache.get(id);
    if (hit && hit.group === o && hit.joint && under(hit.joint, o)) return;
    let joint: THREE.Object3D | null = null;
    o.traverse((c) => { if (!joint && HEAD_JOINT.test(c.name)) joint = c; });
    cache.set(id, { group: o, joint });
  });
}

/** A missing figure (still loading, or not drawn) is looked for again at most this often: one walk of the scene. */
const RETRY_MS = 500;
let refreshedAt = Number.NEGATIVE_INFINITY;

/**
 * The drawn head's plan position of person `id` into `out` (x, z); false when no figure of theirs is drawn, and then
 * `out` is untouched. `scene` is the root to look in once a figure is new or rebuilt; `nowMs` paces that look.
 */
export function drawnHeadXZ(scene: THREE.Object3D, id: string, out: THREE.Vector3, nowMs: number): boolean {
  let e = cache.get(id);
  if ((!e || !e.group.parent || !e.joint || !under(e.joint, e.group)) && nowMs - refreshedAt >= RETRY_MS) {
    refreshedAt = nowMs;
    refresh(scene);
    e = cache.get(id);
  }
  if (!e?.joint || !e.group.parent || !under(e.joint, e.group)) return false;
  const m = e.joint.matrixWorld.elements;
  out.x = m[12];
  out.z = m[14];
  return true;
}
