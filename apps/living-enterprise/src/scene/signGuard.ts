/**
 * A floating text label is either readable or absent. One cut off by the frame, tucked behind the page header, or so close it fills
 * the view is clutter: such a label simply is not drawn from that camera. Not for what is mounted in the room (BrandWall's plates and
 * boards): a sign on a wall does not leave when someone walks up to it (review r3-2: from 3 m and 6 m the logos were gone, by the width
 * rule below, leaving a bare panel).
 */
import * as THREE from "three";

/** Normalised device y above which the floating header and KPI bar sit, at 900 px tall. */
const TOP_BAND = 0.74;
const BOTTOM_BAND = -0.9;
const SIDE_BAND = 0.97;
/** Wider than this (in normalised device units, 2 = the whole frame), a label stops being a label. */
const MAX_WIDTH_NDC = 0.62;

const _v = new THREE.Vector3();

/** The floating UI right now, in normalised device coordinates; kept current by the name tags' projector. */
let uiPanels: { l: number; r: number; t: number; b: number }[] = [];
export function setUiPanels(panels: typeof uiPanels): void { uiPanels = panels; }

/** True when a sign facing along z fits entirely in the free part of the frame, in front of the camera. */
export function signFitsFrame(camera: THREE.Camera, x: number, y: number, z: number, width: number, height: number): boolean {
  // Signs face +z; from behind one is a blank slab.
  if (camera.position.z < z) return false;
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const [dx, dy] of [[-0.5, -0.5], [0.5, -0.5], [-0.5, 0.5], [0.5, 0.5]]) {
    _v.set(x + dx * width, y + dy * height, z).project(camera);
    if (_v.z > 1 || _v.z < -1) return false;
    if (Math.abs(_v.x) > SIDE_BAND || _v.y > TOP_BAND || _v.y < BOTTOM_BAND) return false;
    minX = Math.min(minX, _v.x);
    maxX = Math.max(maxX, _v.x);
    minY = Math.min(minY, _v.y);
    maxY = Math.max(maxY, _v.y);
  }
  if (maxX - minX > MAX_WIDTH_NDC) return false;
  // Half under a card or a bar, it is no use to anyone.
  return !uiPanels.some((p) => minX < p.r && maxX > p.l && minY < p.t && maxY > p.b);
}
