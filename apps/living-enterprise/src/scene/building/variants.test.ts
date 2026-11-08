// @vitest-environment node
/** Every floor view draws exactly one variant of each floor it shows, and none of a floor it hides (T-14 pre-warm). */
import { describe, expect, it } from "vitest";
import { FLOORS } from "@/engine/levels";
import { CAMERA_PRESETS } from "@/engine/presets";
import { floorView, isCut, type FloorView } from "./floorView";
import { INTERIOR_VARIANTS, STOREY_VARIANTS, interiorShown, storeyShown } from "./variants";

const VIEWS: FloorView[] = [
  floorView({ viewFloor: null, mode: "orbit", preset: "executive-overview", intro: true }),
  ...CAMERA_PRESETS.map((preset) => floorView({ viewFloor: null, mode: "orbit", preset, intro: false })),
  ...FLOORS.map((f) => floorView({ viewFloor: f, mode: "walk", preset: "executive-overview", intro: false })),
  floorView({ viewFloor: null, mode: "orbit", preset: "isometric", intro: false, department: "pharmacy" }),
];

describe("floor variants", () => {
  it("are unique and cover every lod and cut a view can ask for", () => {
    expect(new Set(STOREY_VARIANTS.map((v) => v.key)).size).toBe(STOREY_VARIANTS.length);
    expect(STOREY_VARIANTS).toHaveLength(7);
    expect(INTERIOR_VARIANTS).toHaveLength(5);
  });

  it.each(VIEWS.map((v, i) => [i, v] as const))("view %i: one storey variant per floor shown, none for a hidden floor, interiors on full floors only", (_, view) => {
    for (const f of FLOORS) {
      const storeys = STOREY_VARIANTS.filter((v) => v.floor === f && storeyShown(view, v));
      const interiors = INTERIOR_VARIANTS.filter((v) => v.floor === f && interiorShown(view, v));
      if (view.show[f] === "hidden") {
        expect(storeys).toEqual([]);
        expect(interiors).toEqual([]);
        continue;
      }
      expect(storeys).toHaveLength(1);
      expect(storeys[0]).toMatchObject({ lod: view.show[f], cut: isCut(view, f) });
      expect(interiors).toHaveLength(view.show[f] === "full" ? 1 : 0);
    }
  });
});
