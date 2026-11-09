/**
 * The named people on the floor (demo/namedPeople.ts): a figure with no desk, drawn by the same rule that seats everyone (only a
 * floor in full view, and behind the section line on a cut floor), each standing in a pool of warm light from above. One extra draw
 * call for the pool. Empty in Live Mode, where the store holds nobody.
 */
import { useMemo } from "react";
import * as THREE from "three";
import { useStore } from "@/engine/store";
import { floorOf } from "@/engine/levels";
import { keepsZ, useFloorView } from "./building/floorView";
import { useFigureGate } from "./figureGate";
import { PersonFigure, type FigureDrive } from "./PersonFigure";
import { geo, makeRadialTexture } from "./sceneMaterials";

const POOL_M = 5.2;

let pool: THREE.MeshBasicMaterial | null = null;
function poolMaterial(): THREE.MeshBasicMaterial {
  pool ??= new THREE.MeshBasicMaterial({ map: makeRadialTexture(), color: "#ffb470", transparent: true, opacity: 0.34, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false });
  return pool;
}

export function NamedPeople({ simpleFigures, lite, drive }: { simpleFigures: boolean; lite: boolean; drive?: FigureDrive }) {
  const named = useStore((s) => s.namedPeople);
  const view = useFloorView();
  const people = useFigureGate();
  const shown = useMemo(() => named.filter((p) => {
    const floor = floorOf(p.workstation.position[1] ?? 0);
    return view.show[floor] === "full" && keepsZ(view, floor, p.workstation.position[2]);
  }), [named, view]);
  return (
    <>
      {shown.map((p) => (
        <group key={p.id} name={`named-${p.id}`} userData={{ floor: floorOf(p.workstation.position[1] ?? 0), level: "full" }} position={p.workstation.position} rotation={[0, p.workstation.rotationY, 0]}>
          <mesh name="named-light-pool" position={[0, 0.025, 0]} rotation={[-Math.PI / 2, 0, 0]} geometry={geo.plane(POOL_M, POOL_M)} material={poolMaterial()} renderOrder={1} />
          {people && <PersonFigure person={p} simple={simpleFigures} lite={lite} shadows={!lite} drive={drive} />}
        </group>
      ))}
    </>
  );
}
