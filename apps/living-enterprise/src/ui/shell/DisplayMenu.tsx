/**
 * The header's "Hiển thị" control (owner 2026-11-07: "có mode hiển thị thông tin khi nào cần"): an
 * icon button that opens a small glass popover with the display presets and the per-layer switches
 * (DisplayOptionsForm), opened over the HUD (HeaderPopover.tsx). Keyboard: Enter/Space opens it and moves
 * focus inside, Tab stays inside, Escape or a click elsewhere closes it and focus returns to the button.
 */
import { useCallback, useEffect, useId, useRef, useState } from "react";
import clsx from "clsx";
import { SlidersHorizontal } from "lucide-react";
import { useStore } from "@/engine/store";
import { DISPLAY_PRESET_LABEL } from "@/engine/display";
import { t, useLocale } from "@/i18n";
import { DISPLAY_MSG, DisplayOptionsForm } from "./DisplayOptionsForm";
import { HeaderPopover } from "./HeaderPopover";
import { useFocusTrap } from "./useFocusTrap";

export function DisplayMenu() {
  useLocale();
  const [open, setOpen] = useState(false);
  const preset = useStore((s) => s.displayPreset);
  const button = useRef<HTMLButtonElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  const id = useId();
  const close = useCallback(() => setOpen(false), []);
  useFocusTrap(pop, open, close);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      const target = e.target as Node;
      if (pop.current?.contains(target) || button.current?.contains(target)) return;
      setOpen(false);
    };
    // Escape from anywhere while it is open (the trap only hears it once focus is inside).
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      setOpen(false);
      button.current?.focus({ preventScroll: true });
    };
    window.addEventListener("pointerdown", onDown);
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("pointerdown", onDown); window.removeEventListener("keydown", onKey); };
  }, [open]);
  const label = `${t(DISPLAY_MSG.title)} · ${preset === "custom" ? t(DISPLAY_MSG.custom) : t(DISPLAY_PRESET_LABEL[preset])}`;
  return (
    <div className="relative">
      <button
        ref={button}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-label={label}
        title={label}
        data-testid="display-button"
        onClick={() => setOpen((v) => !v)}
        className={clsx("inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-xs text-ink-2 transition hover:bg-card-2 hover:text-ink", open && "bg-accent-soft text-ink")}
      >
        <SlidersHorizontal aria-hidden className="h-4 w-4" />
        <span className="hidden whitespace-nowrap lg:inline">{t(DISPLAY_MSG.title)}</span>
      </button>
      {open && (
        <HeaderPopover anchor={button}>
          <div
            ref={pop}
            id={id}
            role="dialog"
            aria-label={t(DISPLAY_MSG.title)}
            tabIndex={-1}
            data-testid="display-menu"
            className="glass-strong pointer-events-auto w-[288px] rounded-[var(--radius-card)] border border-line-soft p-3 animate-rise"
          >
            <h2 className="mb-2 text-[13px] font-semibold tracking-tight text-ink">{t(DISPLAY_MSG.title)}</h2>
            <DisplayOptionsForm idPrefix="display" withSmooth />
          </div>
        </HeaderPopover>
      )}
    </div>
  );
}
