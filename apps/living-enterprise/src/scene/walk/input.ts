/**
 * Walk-mode input, one place for every source: the keyboard (WASD / arrows, Shift), the on-screen pad
 * (press-and-hold buttons, the touch joystick) and look deltas (mouse with pointer lock, drag, touch
 * drag). Written by DOM handlers and the pad, read once per frame by the walk rig. Module state, not a
 * store: it changes per pointer event and nothing renders from it.
 */
import type { Intent } from "./physics";

export type PadButton = "forward" | "back" | "left" | "right" | "strafeLeft" | "strafeRight";

export const walkInput = {
  keys: new Set<string>(),
  pad: new Set<PadButton>(),
  /** Touch joystick, −1..1 each (x = strafe right, y = forward). */
  stick: { x: 0, y: 0 },
  /** Look deltas in radians since the last frame (+yaw = left, +pitch = up). */
  lookYaw: 0,
  lookPitch: 0,
  /** Any move or look input since the last frame: stops an auto-walk (the user always wins). */
  touched: false,
};

/** Mouse/touch pixels → radians. */
export const LOOK_PER_PX = 0.0024;

const has = (k: string) => walkInput.keys.has(k);

/** The movement intent this frame from every source: W/S/↑/↓ walk, A/D strafe, ←/→ turn. */
export function readIntent(): Intent {
  const p = walkInput.pad;
  const fwd = (has("KeyW") || has("ArrowUp") || p.has("forward") ? 1 : 0) - (has("KeyS") || has("ArrowDown") || p.has("back") ? 1 : 0);
  const strafe = (has("KeyD") || p.has("strafeRight") ? 1 : 0) - (has("KeyA") || p.has("strafeLeft") ? 1 : 0);
  const turn = (has("ArrowLeft") || p.has("left") ? 1 : 0) - (has("ArrowRight") || p.has("right") ? 1 : 0);
  return {
    forward: Math.max(-1, Math.min(1, fwd + walkInput.stick.y)),
    strafe: Math.max(-1, Math.min(1, strafe + walkInput.stick.x)),
    turn,
    run: has("ShiftLeft") || has("ShiftRight"),
  };
}

export function consumeLook(): { yaw: number; pitch: number } {
  const out = { yaw: walkInput.lookYaw, pitch: walkInput.lookPitch };
  walkInput.lookYaw = 0;
  walkInput.lookPitch = 0;
  return out;
}

export function clearInput(): void {
  walkInput.keys.clear();
  walkInput.pad.clear();
  walkInput.stick.x = 0;
  walkInput.stick.y = 0;
  walkInput.lookYaw = 0;
  walkInput.lookPitch = 0;
  walkInput.touched = false;
}

/** Keys walk mode takes for movement (E/F/G are actions, handled by the rig's key listener). */
export const MOVE_KEYS = new Set(["KeyW", "KeyA", "KeyS", "KeyD", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "ShiftLeft", "ShiftRight"]);
