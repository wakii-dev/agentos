/**
 * The named people on the floor (demo/namedPeople.ts): a figure at a place of their own, drawn by the same rule that seats everyone (only
 * a floor in full view, and behind the section line on a cut floor), with the place itself (building/pieces/executive.ts, a draw call per
 * finish) in a pool of warm light from above (one more). Empty in Live Mode, where the store holds nobody, so none of this is drawn.
 */
import { useMemo } from "react";
import * as THREE from "three";
import type { HumanColleague } from "@/domain/types";
import { useStore } from "@/engine/store";
import { floorOf } from "@/engine/levels";
import { Batch, pieceAt } from "./building/batch";
import { BatchMeshes } from "./building/BatchMeshes";
import { keepsZ, useFloorView } from "./building/floorView";
import { executivePlace, NAME_PLATE } from "./building/pieces/executive";
import { HEAD_OF_TECH_PLINTH } from "./building/plan";
import { useFigureGate } from "./figureGate";
import { PersonFigure, type FigureDrive } from "./PersonFigure";
import { geo, makeRadialTexture } from "./sceneMaterials";

const POOL_M = 6.2;

let pool: THREE.MeshBasicMaterial | null = null;
function poolMaterial(): THREE.MeshBasicMaterial {
  pool ??= new THREE.MeshBasicMaterial({ map: makeRadialTexture(), color: "#ffb470", transparent: true, opacity: 0.34, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false });
  return pool;
}

function PlaceFurniture() {
  const geometries = useMemo(() => {
    const b = new Batch();
    executivePlace(pieceAt(b, 0, 0));
    return b.build();
  }, []);
  return <BatchMeshes name="named-place" geometries={geometries} near />;
}

/** Two lines in dark letters on brass (black and gold read as a memorial plaque, film review); the owner's facts only (demo/namedPeople.ts). One texture, once. */
let plate: THREE.MeshBasicMaterial | null = null;
function plateMaterial(person: HumanColleague): THREE.MeshBasicMaterial {
  if (plate) return plate;
  const c = document.createElement("canvas");
  c.width = 1024;
  c.height = 256;
  const ctx = c.getContext("2d")!;
  ctx.fillStyle = "#c9a56b";
  ctx.fillRect(0, 0, 1024, 256);
  ctx.fillStyle = "#231a12";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = "600 96px Inter, 'Segoe UI', Arial, sans-serif";
  ctx.fillText(person.name?.vi ?? person.role.vi, 512, 92);
  ctx.font = "400 72px Inter, 'Segoe UI', Arial, sans-serif";
  ctx.fillText(person.role.vi, 512, 186);
  const map = new THREE.CanvasTexture(c);
  map.colorSpace = THREE.SRGBColorSpace;
  map.anisotropy = 8;
  plate = new THREE.MeshBasicMaterial({ map, toneMapped: false });
  return plate;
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
          <PlaceFurniture />
          <mesh name="named-plate" position={NAME_PLATE.at} rotation={[NAME_PLATE.tilt, 0, 0]} geometry={geo.plane(NAME_PLATE.w, NAME_PLATE.h)} material={plateMaterial(p)} />
          <mesh name="named-light-pool" position={[0, HEAD_OF_TECH_PLINTH.y + 0.012, 0.5]} rotation={[-Math.PI / 2, 0, 0]} geometry={geo.plane(POOL_M, POOL_M)} material={poolMaterial()} renderOrder={1} />
          {people && <group position={[0, HEAD_OF_TECH_PLINTH.y, 0]}><PersonFigure person={p} simple={simpleFigures} lite={lite} shadows={!lite} drive={drive} /></group>}
        </group>
      ))}
    </>
  );
}
