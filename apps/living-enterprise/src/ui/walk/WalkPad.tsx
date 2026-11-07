/**
 * On-screen movement: press-and-hold buttons (turn, walk, step sideways) for mouse and keyboard users,
 * and a touch joystick on coarse pointers. Both write the walk input module, which the walk rig reads
 * once per frame; releasing (or losing the pointer) always stops.
 */
import { useRef, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ChevronsLeft, ChevronsRight } from "lucide-react";
import { t, useLocale } from "@/i18n";
import { walkInput, type PadButton } from "@/scene/walk/input";
import { WALK } from "./messages";

const press = (b: PadButton) => { walkInput.pad.add(b); walkInput.touched = true; };
const release = (b: PadButton) => { walkInput.pad.delete(b); };

function HoldButton({ button, label, children }: { button: PadButton; label: string; children: ReactNode }) {
  const down = (e: PointerEvent<HTMLButtonElement>) => { e.currentTarget.setPointerCapture?.(e.pointerId); press(button); };
  const up = () => release(button);
  // Space / Enter hold the button too (keyboard users), like the pointer.
  const key = (e: KeyboardEvent<HTMLButtonElement>, on: boolean) => {
    if (e.key !== " " && e.key !== "Enter") return;
    e.preventDefault();
    if (on) press(button); else release(button);
  };
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      data-testid={`walk-pad-${button}`}
      onPointerDown={down}
      onPointerUp={up}
      onPointerCancel={up}
      onLostPointerCapture={up}
      onBlur={up}
      onKeyDown={(e) => key(e, true)}
      onKeyUp={(e) => key(e, false)}
      onContextMenu={(e) => e.preventDefault()}
      className="flex h-9 w-9 touch-none select-none items-center justify-center rounded-xl border border-line bg-card-2/70 text-ink-2 transition hover:border-line-strong hover:text-ink active:scale-95 active:bg-accent-soft"
    >
      {children}
    </button>
  );
}

const ICON = "h-4 w-4";

export function WalkPad() {
  useLocale();
  return (
    <div role="group" aria-label={t(WALK.pad)} className="grid grid-cols-3 gap-1">
      <HoldButton button="strafeLeft" label={t(WALK.strafeLeft)}><ChevronsLeft aria-hidden className={ICON} /></HoldButton>
      <HoldButton button="forward" label={t(WALK.forward)}><ArrowUp aria-hidden className={ICON} /></HoldButton>
      <HoldButton button="strafeRight" label={t(WALK.strafeRight)}><ChevronsRight aria-hidden className={ICON} /></HoldButton>
      <HoldButton button="left" label={t(WALK.turnLeft)}><ArrowLeft aria-hidden className={ICON} /></HoldButton>
      <HoldButton button="back" label={t(WALK.back)}><ArrowDown aria-hidden className={ICON} /></HoldButton>
      <HoldButton button="right" label={t(WALK.turnRight)}><ArrowRight aria-hidden className={ICON} /></HoldButton>
    </div>
  );
}

const STICK_R = 34;

/** Touch joystick: drag the knob; the further from the centre, the faster. */
export function WalkStick() {
  useLocale();
  const knob = useRef<HTMLSpanElement>(null);
  const origin = useRef<{ id: number; x: number; y: number } | null>(null);
  const set = (dx: number, dy: number) => {
    const l = Math.hypot(dx, dy);
    const k = l > STICK_R ? STICK_R / l : 1;
    if (knob.current) knob.current.style.transform = `translate(${dx * k}px, ${dy * k}px)`;
    walkInput.stick.x = (dx * k) / STICK_R;
    walkInput.stick.y = -(dy * k) / STICK_R;
    walkInput.touched = true;
  };
  const end = () => { origin.current = null; set(0, 0); };
  return (
    <div
      role="application"
      aria-label={t(WALK.stick)}
      data-testid="walk-stick"
      className="relative h-[84px] w-[84px] touch-none select-none rounded-full border border-line bg-card-2/60"
      onPointerDown={(e) => { e.currentTarget.setPointerCapture?.(e.pointerId); const r = e.currentTarget.getBoundingClientRect(); origin.current = { id: e.pointerId, x: r.left + r.width / 2, y: r.top + r.height / 2 }; set(e.clientX - origin.current.x, e.clientY - origin.current.y); }}
      onPointerMove={(e) => { const o = origin.current; if (o && o.id === e.pointerId) set(e.clientX - o.x, e.clientY - o.y); }}
      onPointerUp={end}
      onPointerCancel={end}
      onLostPointerCapture={end}
    >
      <span ref={knob} aria-hidden className="absolute left-1/2 top-1/2 -ml-4 -mt-4 h-8 w-8 rounded-full border border-line-strong bg-accent-soft shadow-lg" />
    </div>
  );
}
