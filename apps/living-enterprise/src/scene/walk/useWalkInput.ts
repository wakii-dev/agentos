/**
 * DOM listeners for walk mode, mounted by the walk rig: keys (WASD / arrows / Shift to move, E / F / G
 * to act), mouse look with pointer lock (a click on the stage takes the mouse, Esc gives it back: the
 * browser's own Esc, never a key handler of ours, so the app's dialogs keep their Esc), drag to look
 * without the lock, touch drag to look. Keys are ignored while a text field has focus, with a
 * modifier held, or while a dialog is open; nothing is listened to outside walk mode.
 */
import { useEffect } from "react";
import { useWalk, type WalkAction } from "@/engine/walkStore";
import { clearInput, LOOK_PER_PX, MOVE_KEYS, walkInput } from "./input";

const ACTION_KEYS: Record<string, WalkAction> = { KeyE: "talk", KeyF: "screen", KeyG: "follow" };

/** A text field, a select or an editable element has focus: typing there is not walking. */
export function typingInto(el: Element | null): boolean {
  if (!el || !(el instanceof HTMLElement)) return false;
  const tag = el.tagName;
  if (tag === "TEXTAREA" || tag === "SELECT") return true;
  if (tag === "INPUT") {
    const type = (el as HTMLInputElement).type;
    return !["button", "checkbox", "radio", "range", "reset", "submit", "color", "file", "image"].includes(type);
  }
  return el.isContentEditable;
}

const dialogOpen = () => typeof document !== "undefined" && !!document.querySelector('[aria-modal="true"]');

/** Whether walk mode takes this key event at all. */
export function walkTakesKey(e: Pick<KeyboardEvent, "ctrlKey" | "metaKey" | "altKey">, active: Element | null, dialog: boolean): boolean {
  return !e.ctrlKey && !e.metaKey && !e.altKey && !typingInto(active) && !dialog;
}

const isWalking = () => useWalk.getState().phase === "walking";

export function useWalkInput(canvas: HTMLCanvasElement): void {
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (!isWalking() || e.code === "Escape" || !walkTakesKey(e, document.activeElement, dialogOpen())) return;
      if (MOVE_KEYS.has(e.code)) {
        walkInput.keys.add(e.code);
        walkInput.touched = true;
        // Arrows and space would scroll a focused list; Shift is harmless.
        if (e.code.startsWith("Arrow")) e.preventDefault();
        return;
      }
      const action = ACTION_KEYS[e.code];
      if (action && !e.repeat) useWalk.getState().act(action);
    };
    const onKeyUp = (e: KeyboardEvent) => { walkInput.keys.delete(e.code); };
    const onBlur = () => clearInput();

    let drag: { id: number; x: number; y: number } | null = null;
    const onPointerDown = (e: PointerEvent) => {
      if (!isWalking()) return;
      if (e.pointerType === "mouse" && e.button === 0 && document.pointerLockElement !== canvas && canvas.requestPointerLock) {
        // Some browsers return a promise that rejects (e.g. right after leaving the lock): fall back to drag.
        try { void Promise.resolve(canvas.requestPointerLock()).catch(() => undefined); } catch { /* drag below */ }
      }
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY };
    };
    const onPointerMove = (e: PointerEvent) => {
      if (!isWalking()) return;
      if (document.pointerLockElement === canvas) {
        walkInput.lookYaw -= e.movementX * LOOK_PER_PX;
        walkInput.lookPitch -= e.movementY * LOOK_PER_PX;
        walkInput.touched = true;
        return;
      }
      if (!drag || drag.id !== e.pointerId) return;
      walkInput.lookYaw += (e.clientX - drag.x) * LOOK_PER_PX;
      walkInput.lookPitch += (e.clientY - drag.y) * LOOK_PER_PX;
      walkInput.touched = true;
      drag.x = e.clientX;
      drag.y = e.clientY;
    };
    const onPointerUp = (e: PointerEvent) => { if (drag?.id === e.pointerId) drag = null; };
    const onLock = () => useWalk.getState().report({ pointerLocked: document.pointerLockElement === canvas });

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onBlur);
    canvas.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    window.addEventListener("pointercancel", onPointerUp);
    document.addEventListener("pointerlockchange", onLock);
    return () => {
      // Let go of the mouse first and say so: the browser's pointerlockchange comes after this cleanup has removed its
      // listener, so the walk store would keep "pointer locked" (and its "Esc to release" hint) on.
      if (document.pointerLockElement === canvas) document.exitPointerLock?.();
      if (useWalk.getState().pointerLocked) useWalk.getState().report({ pointerLocked: false });
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onBlur);
      canvas.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      window.removeEventListener("pointercancel", onPointerUp);
      document.removeEventListener("pointerlockchange", onLock);
      clearInput();
    };
  }, [canvas]);
}
