/**
 * Every way a floor can be drawn, built once and kept (T-14, the PERF finding of R3-1): a floor switch
 * (follow-workflow, presentation, a focused department, the tower in section, X-Ray) only changes which
 * variant is visible. Before, each switch rebuilt the floors' merged geometry and disposed the stone's
 * material, which freed its shader program, so the next view compiled it again: 0.4–2.2 s of frozen frame.
 *
 *   storey    lod full | shell × cut (the tower in section; never the ground floor; a shell is never cut)
 *   interior  cut or not, on a floor in full view
 *
 * The top floor is never a shell (nothing stands above it to be in view). Pure.
 */
import { FLOORS, FLOOR_COUNT, type FloorIndex } from "@/engine/levels";
import { isCut, type FloorView } from "./floorView";

export type Lod = "full" | "shell";

export interface StoreyVariant { key: string; floor: FloorIndex; lod: Lod; cut: boolean }

export const STOREY_VARIANTS: readonly StoreyVariant[] = FLOORS.flatMap((floor) => {
  const out: StoreyVariant[] = [{ key: `${floor}-full`, floor, lod: "full", cut: false }];
  if (floor > 0) out.push({ key: `${floor}-full-cut`, floor, lod: "full", cut: true });
  if (floor < FLOOR_COUNT - 1) out.push({ key: `${floor}-shell`, floor, lod: "shell", cut: false });
  return out;
});

export interface InteriorVariant { key: string; floor: FloorIndex; cut: boolean }

export const INTERIOR_VARIANTS: readonly InteriorVariant[] = FLOORS.flatMap((floor) =>
  floor > 0 ? [{ key: `${floor}`, floor, cut: false }, { key: `${floor}-cut`, floor, cut: true }] : [{ key: `${floor}`, floor, cut: false }]);

/** Is this storey variant the one the view draws? */
export function storeyShown(view: FloorView, v: StoreyVariant): boolean {
  const show = view.show[v.floor];
  return show !== "hidden" && (show === "full") === (v.lod === "full") && isCut(view, v.floor) === v.cut;
}

/** Is this interior variant the one the view draws (floors in full view only)? */
export function interiorShown(view: FloorView, v: InteriorVariant): boolean {
  return view.show[v.floor] === "full" && isCut(view, v.floor) === v.cut;
}
