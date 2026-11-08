/**
 * The interior of every floor (building/floorInterior.ts): fixtures, rooms, lobby, lift lobby and zone
 * dressing merged per finish, one group per floor lifted onto it and tagged `userData.floor`. Every variant
 * (cut or not, building/variants.ts) is built once and kept; the view shows the one of each floor in full
 * view, so a floor switch builds nothing (T-14). Floors in shell or hidden show none of it.
 */
import { useMemo } from "react";
import { floorY, type FloorIndex } from "@/engine/levels";
import { useStore } from "@/engine/store";
import type { Department } from "@/domain/types";
import { usePeople } from "../people";
import type { Seated } from "../floorplan";
import { BatchMeshes } from "./BatchMeshes";
import type { FloorView } from "./floorView";
import { interiorGeometry } from "./floorInterior";
import { MeetingPeople } from "./MeetingPeople";
import { INTERIOR_VARIANTS, interiorShown } from "./variants";

function FloorInterior({ floor, cut, visible, people, departments }: { floor: FloorIndex; cut: boolean; visible: boolean; people: readonly Seated[]; departments: readonly Department[] }) {
  const geometries = useMemo(() => interiorGeometry(floor, cut, people, departments), [floor, cut, people, departments]);
  return (
    <group name={`interior-${floor}`} position={[0, floorY(floor), 0]} visible={visible} userData={{ floor, level: "full", variant: cut ? "cut" : "whole" }}>
      <BatchMeshes name={`interior-${floor}`} geometries={geometries} near />
    </group>
  );
}

export function Interior({ view }: { view: FloorView }) {
  const people = usePeople();
  const departments = useStore((s) => s.departments);
  return (
    <group name="interiors">
      {INTERIOR_VARIANTS.map((v) => <FloorInterior key={v.key} floor={v.floor} cut={v.cut} visible={interiorShown(view, v)} people={people} departments={departments} />)}
      <MeetingPeople view={view} />
    </group>
  );
}
