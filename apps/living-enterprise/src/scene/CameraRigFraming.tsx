/**
 * Keeps the subject in the visible area when the floating panel is open, by shifting the view (the
 * camera's view offset), not the camera. Split out of CameraRig.tsx (size budget); re-exported there.
 */
import { useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { useStore } from "@/engine/store";

/** Half the width the floating panel covers: the subject shifts this far left when it is open. */
const PANEL_SHIFT = 200;

/** Keeps the subject in the visible area when the panel is open, by shifting the view, not the camera. */
export function StageFraming() {
  const offset = useRef(0);
  const sized = useRef({ w: 0, h: 0 });
  useFrame(({ camera, size }, dt) => {
    const s = useStore.getState();
    const goal = s.panelOpen ? PANEL_SHIFT : 0;
    const next = s.reducedMotion ? goal : offset.current + (goal - offset.current) * (1 - Math.exp(-dt * 5));
    const value = Math.abs(next - goal) < 0.25 ? goal : next;
    if (value === offset.current && sized.current.w === size.width && sized.current.h === size.height) return;
    offset.current = value;
    sized.current = { w: size.width, h: size.height };
    const cam = camera as THREE.PerspectiveCamera;
    if (value === 0) cam.clearViewOffset();
    else cam.setViewOffset(size.width, size.height, value, 0, size.width, size.height);
  });
  return null;
}
