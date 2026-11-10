/**
 * What the camera can see this frame, for work that only matters on screen (Stage 6A: ~70 rigged
 * figures animated, skinned and shadowed every frame, most of them off screen under the follow
 * camera). One frustum per frame, shared by every caller; a sphere test per figure.
 *
 * `hideWhenCulled` makes a hidden subtree free: three.js recomputes every world matrix every frame
 * whether an object is visible or not, so a culled figure's ~50 bones are skipped here too. Its
 * matrices are recomputed the first frame it is visible again (the parent forces them).
 */
import * as THREE from "three";

const frustum = new THREE.Frustum();
const viewProj = new THREE.Matrix4();
const sphere = new THREE.Sphere();
let stamp = Number.NaN;
let camId = -1;

/** Is a sphere at (x, y, z) of radius `r` inside the camera's view? `frame` keys the shared frustum (the frame clock). */
export function inView(camera: THREE.Camera, frame: number, x: number, y: number, z: number, r: number): boolean {
  if (frame !== stamp || camera.id !== camId) {
    camera.updateMatrixWorld();
    viewProj.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    frustum.setFromProjectionMatrix(viewProj);
    stamp = frame;
    camId = camera.id;
  }
  sphere.center.set(x, y, z);
  sphere.radius = r;
  return frustum.intersectsSphere(sphere);
}

const base = THREE.Object3D.prototype.updateMatrixWorld;

/**
 * While `obj.visible` is false, or `frozen()` says this frame changed nothing in the subtree (and its
 * parent did not move it), the subtree's world matrices are not recomputed (see the module note).
 */
export function hideWhenCulled(obj: THREE.Object3D, frozen: () => boolean = () => false): void {
  obj.updateMatrixWorld = function updateWhenVisible(this: THREE.Object3D, force?: boolean) {
    if (this.visible && !frozen()) base.call(this, force);
  };
}

/** While `frozen()`, the skeleton keeps last frame's bone palette (53 matrix products and an upload saved). */
export function freezeSkeleton(skeleton: THREE.Skeleton, frozen: () => boolean): void {
  const update = skeleton.update.bind(skeleton);
  skeleton.update = () => { if (!frozen()) update(); };
}
