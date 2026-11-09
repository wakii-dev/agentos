/**
 * Draws the tick of decisionState.ts on the real page: it finds the page mesh in the approver's own figure (the shared paper
 * material on the paper geometry, figureLook.ts), and sits just in front of it towards the lens, turned to the lens, so it reads
 * from any shot. A figure drawn without the rig has no page: the tick then stands where the page would be, in front of the chest.
 * Unlit, under the bloom threshold, one mesh, hidden when there is nothing to show.
 */
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { floorOf } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { STATE_HEX } from "@/ui/labels";
import { currentFloorView } from "../building/floorView";
import { paperGeometry, PAPER_MAT } from "../figureLook";
import { liveAnchor } from "../liveAnchor";
import { findPerson } from "../people";
import { decisionMarkOf } from "./decisionState";

/** The tick's sprite (m), its share of the page: at the tour's 3.5 m about 70 px. */
const MARK_M = 0.22;
/** How far in front of the page, towards the lens (m), and how far down its face the tick sits, where a signature goes. */
const FRONT_M = 0.05;
const LOWER_M = 0.03;
/** With no page to sit on: this far below the head (m). */
const CHEST_M = 0.35;

function makeTick(accent: string): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = c.height = 256;
  const x = c.getContext("2d")!;
  const halo = x.createRadialGradient(128, 128, 60, 128, 128, 128);
  halo.addColorStop(0, `${accent}aa`);
  halo.addColorStop(1, `${accent}00`);
  x.fillStyle = halo;
  x.fillRect(0, 0, 256, 256);
  x.beginPath();
  x.arc(128, 128, 78, 0, Math.PI * 2);
  x.fillStyle = accent;
  x.fill();
  x.lineWidth = 7;
  x.strokeStyle = "#ffffff";
  x.stroke();
  x.beginPath();
  x.moveTo(88, 132);
  x.lineTo(116, 162);
  x.lineTo(170, 98);
  x.lineCap = "round";
  x.lineJoin = "round";
  x.lineWidth = 22;
  x.strokeStyle = "#ffffff";
  x.stroke();
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

const _p = new THREE.Vector3();
const _toLens = new THREE.Vector3();

export function DecisionMark() {
  const mesh = useRef<THREE.Mesh>(null);
  const material = useMemo(() => new THREE.MeshBasicMaterial({ map: makeTick(STATE_HEX.COMPLETED), transparent: true, depthWrite: false, toneMapped: false, opacity: 0, color: new THREE.Color(0.98, 0.98, 0.98) }), []);
  useEffect(() => () => { material.map?.dispose(); material.dispose(); }, [material]);
  const page = useRef<{ who: string; mesh: THREE.Object3D | null } | null>(null);
  useFrame(({ camera, scene }) => {
    const m = mesh.current;
    if (!m) return;
    const s = useStore.getState();
    const mark = decisionMarkOf(s);
    const person = mark ? findPerson(s, mark.approverId) : undefined;
    if (!mark || !person) { m.visible = false; return; }
    if (page.current?.who !== person.id) {
      let found: THREE.Object3D | null = null;
      const paper = paperGeometry();
      scene.getObjectByName(`worker-${person.id}`)?.traverse((o) => { if ((o as THREE.Mesh).material === PAPER_MAT && (o as THREE.Mesh).geometry === paper) found = o; });
      page.current = { who: person.id, mesh: found };
    }
    const held = page.current.mesh;
    if (held && held.visible) {
      held.getWorldPosition(_p);
      _p.y -= LOWER_M;
    } else if (held) {
      // The page has been handed on: the moment is over.
      m.visible = false;
      return;
    } else {
      const head = liveAnchor(s, person).head;
      _p.set(head[0], head[1] - CHEST_M, head[2]);
    }
    // One rule with the people: a floor not drawn in full shows no mark of its own (the camera has moved on).
    const floor = floorOf(_p.y);
    if (currentFloorView().show[floor] !== "full") { m.visible = false; return; }
    _toLens.copy(camera.position).sub(_p).normalize();
    m.position.copy(_p).addScaledVector(_toLens, FRONT_M);
    m.quaternion.copy(camera.quaternion);
    m.userData.floor = floor;
    material.opacity = mark.opacity;
    m.visible = true;
  });
  return (
    <mesh ref={mesh} name="decision-mark" visible={false} material={material} renderOrder={5}>
      <planeGeometry args={[MARK_M, MARK_M]} />
    </mesh>
  );
}
