/**
 * The header's "Thêm" menu (owner 2026-11-08: fewer features on the main screen): one calm entry beside "Hiển thị",
 * in the same pill and popover style, that lists the secondary features (moreFeatures.ts) and opens each the way its
 * old button did. Keyboard: Enter/Space or ArrowDown opens it on the first item, arrows / Home / End move, Enter or
 * Space acts, Escape or a click elsewhere closes it and focus returns to the button; Tab leaves it closed. An item
 * that cannot be used now says why on its second line and is skipped by the arrows.
 *
 * X-Ray's key (X, Esc) stays as it was: the hook lives here now that its header button has moved into this menu.
 */
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import clsx from "clsx";
import { Check, ChevronRight, Ellipsis } from "lucide-react";
import { useStore } from "@/engine/store";
import { t, useLocale } from "@/i18n";
import { useXrayKeys } from "@/ui/xray/XrayToggle";
import { HeaderPopover } from "./HeaderPopover";
import { MORE_FEATURES, MORE_MSG, type MoreFeature } from "./moreFeatures";

function Item({ f, index, onRun, onMove }: { f: MoreFeature; index: number; onRun: (f: MoreFeature) => void; onMove: (from: number, by: number | "first" | "last") => void }) {
  const on = useStore(f.on);
  const blocked = useStore(f.blocked);
  const hint = useStore(f.hint);
  const toggle = f.kind === "toggle";
  const Icon = f.icon;
  return (
    <button
      type="button"
      role={toggle ? "menuitemcheckbox" : "menuitem"}
      aria-checked={toggle ? on : undefined}
      aria-disabled={blocked ? true : undefined}
      data-testid={`more-item-${f.id}`}
      data-index={index}
      data-on={toggle ? String(on) : undefined}
      tabIndex={-1}
      onClick={() => { if (!blocked) onRun(f); }}
      onKeyDown={(e) => {
        if (e.key === "ArrowDown") { e.preventDefault(); onMove(index, 1); }
        else if (e.key === "ArrowUp") { e.preventDefault(); onMove(index, -1); }
        else if (e.key === "Home") { e.preventDefault(); onMove(index, "first"); }
        else if (e.key === "End") { e.preventDefault(); onMove(index, "last"); }
      }}
      className={clsx(
        "flex w-full items-start gap-2.5 rounded-lg px-2 py-1.5 text-left transition focus-visible:bg-card-2",
        blocked ? "cursor-not-allowed opacity-55" : "hover:bg-card-2",
      )}
    >
      <Icon aria-hidden className={clsx("mt-0.5 h-4 w-4 shrink-0", on ? "text-accent" : "text-muted")} />
      <span className="min-w-0 flex-1">
        <span className="block text-[13px] font-medium leading-5 text-ink">{t(f.label)}</span>
        <span className="block text-[11px] leading-snug text-muted">{t(blocked ?? hint)}</span>
      </span>
      {/* A toggle shows its check; a feature that opens, where it goes. */}
      {toggle ? (
        <span aria-hidden className={clsx("mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded border", on ? "border-accent bg-accent text-accent-ink" : "border-line-strong")}>
          {on && <Check className="h-3 w-3" />}
        </span>
      ) : (
        <ChevronRight aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-muted" />
      )}
    </button>
  );
}

export function MoreMenu() {
  useLocale();
  useXrayKeys();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const id = useId();

  const items = useCallback(() => Array.from(menu.current?.querySelectorAll<HTMLButtonElement>('[role^="menuitem"]') ?? []), []);
  const usable = useCallback(() => items().filter((el) => el.getAttribute("aria-disabled") !== "true"), [items]);
  const close = useCallback((refocus: boolean) => {
    setOpen(false);
    if (refocus) button.current?.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    if (!open) return;
    usable()[0]?.focus({ preventScroll: true });
    const onDown = (e: PointerEvent) => {
      const target = e.target as Node;
      if (menu.current?.contains(target) || button.current?.contains(target)) return;
      setOpen(false);
    };
    // Capture phase: Escape closes the menu before a feature's own Escape (X-Ray, the day) hears it.
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(true); }
      else if (e.key === "Tab") setOpen(false);
    };
    window.addEventListener("pointerdown", onDown);
    window.addEventListener("keydown", onKey, true);
    return () => { window.removeEventListener("pointerdown", onDown); window.removeEventListener("keydown", onKey, true); };
  }, [open, close, usable]);

  const move = (from: number, by: number | "first" | "last") => {
    const list = usable();
    if (list.length === 0) return;
    if (by === "first") { list[0].focus(); return; }
    if (by === "last") { list[list.length - 1].focus(); return; }
    const at = list.findIndex((el) => Number(el.dataset.index) === from);
    list[(at + by + list.length) % list.length].focus();
  };
  // A toggle leaves focus on the button; a feature that opens takes the focus it needs (the composer's field).
  const run = (f: MoreFeature) => {
    close(f.kind === "toggle");
    f.run({ navigate });
  };

  return (
    <div className="relative">
      <button
        ref={button}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-label={t(MORE_MSG.menu)}
        title={t(MORE_MSG.menu)}
        data-testid="more-button"
        onClick={() => setOpen((v) => !v)}
        onKeyDown={(e) => { if (e.key === "ArrowDown" && !open) { e.preventDefault(); setOpen(true); } }}
        className={clsx("inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-xs text-ink-2 transition hover:bg-card-2 hover:text-ink", open && "bg-accent-soft text-ink")}
      >
        <Ellipsis aria-hidden className="h-4 w-4" />
        <span className="hidden whitespace-nowrap lg:inline">{t(MORE_MSG.button)}</span>
      </button>
      {open && (
        <HeaderPopover anchor={button}>
          <div
            ref={menu}
            id={id}
            role="menu"
            aria-label={t(MORE_MSG.menu)}
            data-testid="more-menu"
            className="glass-strong pointer-events-auto w-[328px] rounded-[var(--radius-card)] border border-line-soft p-1.5 animate-rise"
          >
            {MORE_FEATURES.map((f, i) => <Item key={f.id} f={f} index={i} onRun={run} onMove={move} />)}
          </div>
        </HeaderPopover>
      )}
    </div>
  );
}
