// @vitest-environment node
/**
 * look-2, the banding on the rugs: a floor covering loses every depth tie with what lies on it (finishes.ts COVERING_OFFSET),
 * and the zones' rugs lie low, under the band where the floor's overlays are drawn. The pixel check is e2e/look.spec.ts
 * "no banding".
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { Batch } from "./batch";
import { COVERING_OFFSET, finishMaterial } from "./finishes";
import { ZONE_RUG_EDGE_TOP, ZONE_RUG_TOP, zoneRug } from "./pieces/workplace";
import { ZONES } from "./zones";

/** The lowest overlay drawn on a floor today: the desks' light pools and the team pods' rugs, 16 mm (WorkstationScreens, PodMarkers). */
const OVERLAY_BAND_M = 0.016;
/** The stone top of the floor (Slab.tsx). */
const STONE_TOP_M = 0.002;

describe("floor coverings", () => {
  it("the felt (every rug) is drawn a few depth steps back, by a constant, never by the slope", () => {
    const m = finishMaterial("felt");
    expect(m.polygonOffset).toBe(true);
    // A slope term grows with the grazing angle past the 14 mm between a rug and the stone under it.
    expect(m.polygonOffsetFactor).toBe(0);
    expect(m.polygonOffsetUnits).toBeGreaterThanOrEqual(4);
    expect(m.polygonOffsetUnits).toBe(COVERING_OFFSET.polygonOffsetUnits);
  });

  it("no other finish is offset: only coverings give way", () => {
    for (const f of ["fabric", "leather", "metal", "stone", "concrete", "frame", "glow"] as const) expect(finishMaterial(f).polygonOffset, f).toBe(false);
  });

  it("a zone's rug lies at least 6 mm under the overlays' band and 6 mm over the stone", () => {
    expect(OVERLAY_BAND_M - ZONE_RUG_EDGE_TOP).toBeGreaterThanOrEqual(0.006 - 1e-9);
    expect(ZONE_RUG_TOP - STONE_TOP_M).toBeGreaterThanOrEqual(0.006 - 1e-9);
    for (const z of ZONES.slice(0, 6)) {
      const b = new Batch();
      zoneRug(b, z);
      const built = b.build();
      for (const g of Object.values(built)) {
        const bb = (g as THREE.BufferGeometry).boundingBox!;
        expect(bb.max.y, z.id).toBeLessThanOrEqual(ZONE_RUG_EDGE_TOP + 1e-6);
        expect(bb.min.y, z.id).toBeGreaterThanOrEqual(-1e-6);
      }
    }
  });
});
