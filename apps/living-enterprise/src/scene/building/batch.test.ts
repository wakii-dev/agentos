// @vitest-environment node
/**
 * The batch's merge (building/batch.ts): written straight into typed arrays (intro-2: the per-part copy and merge
 * were most of the first frame's long task). Every part keeps its triangles, normals, uvs and colour: the merged,
 * indexed geometry unrolled equals each part placed on its own by three.js (`applyMatrix4`), in order, for an
 * indexed shape, an unindexed one, one with no normals (flat normals computed once) and one with no uvs.
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { Batch } from "./batch";

function placed(g: THREE.BufferGeometry, m: THREE.Matrix4): THREE.BufferGeometry {
  const src = g.index ? g.toNonIndexed() : g.clone();
  if (!src.getAttribute("normal")) src.computeVertexNormals();
  return src.applyMatrix4(m);
}

describe("Batch.build", () => {
  it("keeps every part's triangles, normals, uvs and colour, in order", () => {
    const box = new THREE.BoxGeometry(1, 2, 3);
    const flat = new THREE.CylinderGeometry(0.5, 0.7, 1, 7).toNonIndexed();
    const bare = new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute([0, 0, 0, 1, 0, 0, 0, 1, 1, 1, 1, 0, 0, 0, 2, 0, 1, 2], 3));
    const m1 = new THREE.Matrix4().compose(new THREE.Vector3(1, 2, 3), new THREE.Quaternion().setFromEuler(new THREE.Euler(0.3, 1.1, -0.4)), new THREE.Vector3(2, 0.5, 1.5));
    const m2 = new THREE.Matrix4().makeTranslation(-4, 0, 7);
    const m3 = new THREE.Matrix4().makeRotationY(0.8);
    const b = new Batch();
    b.add("wood", box, m1, "#336699");
    b.add("wood", flat, m2, "#ffcc00", 1.5);
    b.add("wood", bare, m3);
    const out = b.build().wood!;
    expect(out.index).not.toBeNull();
    const merged = out.toNonIndexed();
    const parts = [[box, m1], [flat, m2], [bare, m3]] as const;
    const colours = [new THREE.Color("#336699"), new THREE.Color("#ffcc00").multiplyScalar(1.5), new THREE.Color("#ffffff")];
    let at = 0;
    parts.forEach(([g, m], k) => {
      const ref = placed(g, m);
      const n = ref.getAttribute("position").count;
      for (let i = 0; i < n; i++) {
        for (const [name, size] of [["position", 3], ["normal", 3]] as const) {
          for (let c = 0; c < size; c++) expect(merged.getAttribute(name).getComponent(at + i, c)).toBeCloseTo(ref.getAttribute(name).getComponent(i, c), 5);
        }
        const uv = ref.getAttribute("uv");
        for (let c = 0; c < 2; c++) expect(merged.getAttribute("uv").getComponent(at + i, c)).toBeCloseTo(uv ? uv.getComponent(i, c) : 0, 6);
        const col = merged.getAttribute("color");
        expect([col.getX(at + i), col.getY(at + i), col.getZ(at + i)]).toEqual([colours[k].r, colours[k].g, colours[k].b].map((v) => expect.closeTo(v, 6)));
      }
      at += n;
    });
    expect(merged.getAttribute("position").count).toBe(at);
    expect(out.boundingBox).not.toBeNull();
  });
});
