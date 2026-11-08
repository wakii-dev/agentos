/**
 * "Hai tương lai" drawn in the frame budget (spec R-26, §Design "Hai tương lai: kế hoạch vẽ trong ngân sách"):
 * one scene graph, two cameras, two scissored passes into the composer's one frame buffer. The left half is
 * today's office; the right half is the same view with camera layer 1 on, where the Δ extra desks and people
 * live (ExtraTeam.tsx). Both cameras copy the rig's camera (CameraRig frames the department for a half-width
 * frame while the split is on), so orbiting moves both worlds together.
 *
 * The pass replaces the composer's own RenderPass (Effects.tsx `renderPass`), so the scene is drawn into the
 * same frame buffer as always and the same grade follows (tone mapping, toe, vignette, edge smoothing): no
 * scene material is recompiled for a new output (EffectsTier.fxPipeline). Split off, it is RenderPass, line
 * for line. The shadow map is updated by the first pass at most; the second skips it. Every draw call of both
 * passes is in `window.__le_scene.render` (Office3D.RenderStats sums the frame).
 */
import * as THREE from "three";
import { RenderPass } from "postprocessing";

/** Camera layer of the simulated half's extra desks and people: only the right camera sees it. */
export const SIMULATED_LAYER = 1;

/** Module state the frame reads: set by ParallelLayer from `store.split`. */
export const splitView = { on: false };

/** Left half width in pixels of a buffer `width` wide (the right half takes the odd pixel). */
export const leftWidth = (width: number) => Math.floor(width / 2);

function follow(cam: THREE.PerspectiveCamera, main: THREE.PerspectiveCamera, aspect: number, layers: number): void {
  main.updateMatrixWorld();
  main.matrixWorld.decompose(cam.position, cam.quaternion, cam.scale);
  cam.fov = main.fov;
  cam.near = main.near;
  cam.far = main.far;
  cam.zoom = main.zoom;
  cam.aspect = aspect;
  cam.layers.mask = layers;
  cam.updateProjectionMatrix();
  cam.updateMatrixWorld();
}

export class SplitRenderPass extends RenderPass {
  readonly left = new THREE.PerspectiveCamera();
  readonly right = new THREE.PerspectiveCamera();

  constructor(scene: THREE.Scene, camera: THREE.Camera) {
    super(scene, camera);
    this.name = "SplitRenderPass";
  }

  render(renderer: THREE.WebGLRenderer, inputBuffer: THREE.WebGLRenderTarget, outputBuffer: THREE.WebGLRenderTarget, deltaTime?: number, stencilTest?: boolean): void {
    const main = this.camera as THREE.PerspectiveCamera;
    if (!splitView.on || this.renderToScreen || !main.isPerspectiveCamera) {
      super.render(renderer, inputBuffer, outputBuffer, deltaTime, stencilTest);
      return;
    }
    const { width: w, height: h } = inputBuffer;
    const lw = leftWidth(w);
    follow(this.left, main, lw / h, main.layers.mask);
    follow(this.right, main, (w - lw) / h, main.layers.mask | (1 << SIMULATED_LAYER));
    const clear = this.clearPass.enabled;
    const skipShadows = this.skipShadowMapUpdate;
    if (clear) this.clearPass.render(renderer, inputBuffer, outputBuffer);
    this.clearPass.enabled = false;
    inputBuffer.scissorTest = true;
    try {
      for (const [cam, x, width] of [[this.left, 0, lw], [this.right, lw, w - lw]] as const) {
        inputBuffer.viewport.set(x, 0, width, h);
        inputBuffer.scissor.set(x, 0, width, h);
        this.camera = cam;
        super.render(renderer, inputBuffer, outputBuffer, deltaTime, stencilTest);
        // One shadow map update a frame, by the first pass.
        this.skipShadowMapUpdate = true;
      }
    } finally {
      this.camera = main;
      this.clearPass.enabled = clear;
      this.skipShadowMapUpdate = skipShadows;
      inputBuffer.viewport.set(0, 0, w, h);
      inputBuffer.scissor.set(0, 0, w, h);
      inputBuffer.scissorTest = false;
    }
  }
}

/** The composer's render pass factory (stable: a new one would rebuild the composer). */
export const splitRenderPass = (scene: THREE.Scene, camera: THREE.Camera) => new SplitRenderPass(scene, camera);
