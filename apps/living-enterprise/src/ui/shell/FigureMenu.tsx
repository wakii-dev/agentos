/**
 * Right-click or long-press on a figure in the office (scene/figurePointer.ts) opens a small radial
 * menu around the pointer: open the profile, follow them with the camera, give them work (the command
 * bar opens with "Giao cho <tên>: "), or walk up to them in first person. Glass discs on a thin ring,
 * kept inside the viewport (figureMenuStore.menuCentre). Keyboard: focus starts on the first action,
 * arrows move round the ring, Enter acts, Escape or a click elsewhere closes. Demo Mode only: the
 * office has nobody to act on in Live Mode.
 */
import { useEffect, useRef } from "react";
import clsx from "clsx";
import { Footprints, Send, UserRound, Video } from "lucide-react";
import { useStore } from "@/engine/store";
import { useWalk } from "@/engine/walkStore";
import { defineMessages, t, useLocale } from "@/i18n";
import { actionOffset, MENU_RADIUS, menuCentre, useFigureMenu } from "./figureMenuStore";

export const FIGURE_MENU_MSG = defineMessages({
  menu: { vi: "Thao tác với {name}", en: "Actions for {name}" },
  profile: { vi: "Xem hồ sơ", en: "View profile" },
  follow: { vi: "Theo dõi", en: "Follow" },
  assign: { vi: "Giao việc", en: "Give work" },
  walkTo: { vi: "Đi tới", en: "Walk over" },
  draft: { vi: "Giao cho {name}: ", en: "For {name}: " },
});

type Action = "profile" | "follow" | "assign" | "walkTo";
const ACTIONS: readonly Action[] = ["profile", "follow", "assign", "walkTo"];
const ICON = { profile: UserRound, follow: Video, assign: Send, walkTo: Footprints } as const;

function run(action: Action, id: string, name: string): void {
  const s = useStore.getState();
  if (action === "profile") s.focusWorker(id);
  else if (action === "follow") s.followWorker(id);
  else if (action === "assign") s.openCommandBar(t(FIGURE_MENU_MSG.draft, { name }));
  else useWalk.getState().walkTo(id);
}

export function FigureMenu() {
  useLocale();
  const at = useFigureMenu((s) => s.at);
  const close = useFigureMenu((s) => s.close);
  const demo = useStore((s) => s.mode === "demo");
  const name = useStore((s) => {
    if (!at) return "";
    const w = s.workers.find((x) => x.id === at.id);
    if (w) return w.name;
    const h = s.humans.find((x) => x.id === at.id);
    return h ? t(h.role) : "";
  });
  const root = useRef<HTMLDivElement>(null);
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const open = !!at && demo && name !== "";

  useEffect(() => {
    if (!open) return;
    buttons.current[0]?.focus({ preventScroll: true });
    const onDown = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) close(); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } };
    window.addEventListener("pointerdown", onDown, true);
    window.addEventListener("keydown", onKey, true);
    return () => { window.removeEventListener("pointerdown", onDown, true); window.removeEventListener("keydown", onKey, true); };
  }, [open, close]);

  if (!open || !at) return null;
  const c = menuCentre(at.x, at.y, window.innerWidth, window.innerHeight);
  const half = MENU_RADIUS + 30;
  const move = (i: number, by: number) => buttons.current[(i + by + ACTIONS.length) % ACTIONS.length]?.focus();
  return (
    <div
      ref={root}
      role="menu"
      aria-label={t(FIGURE_MENU_MSG.menu, { name })}
      data-testid="figure-menu"
      data-person={at.id}
      className="pointer-events-none fixed z-30 animate-fade"
      style={{ left: c.x - half, top: c.y - half, width: half * 2, height: half * 2 }}
      onContextMenu={(e) => e.preventDefault()}
    >
      <span aria-hidden className="absolute -translate-x-1/2 -translate-y-1/2 rounded-full border border-line-soft" style={{ left: half, top: half, width: MENU_RADIUS * 2, height: MENU_RADIUS * 2 }} />
      <span aria-hidden className="absolute h-2 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent shadow-[var(--shadow-glow-ai)]" style={{ left: half, top: half }} />
      {ACTIONS.map((a, i) => {
        const Icon = ICON[a];
        const { dx, dy } = actionOffset(i, ACTIONS.length);
        return (
          <button
            key={a}
            ref={(el) => { buttons.current[i] = el; }}
            type="button"
            role="menuitem"
            data-testid={`figure-menu-${a}`}
            onClick={() => { close(); run(a, at.id, name); }}
            onKeyDown={(e) => {
              if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); move(i, 1); }
              if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); move(i, -1); }
            }}
            className={clsx(
              "group glass-strong pointer-events-auto absolute flex h-11 w-11 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-line-soft text-ink-2 transition",
              "hover:border-accent hover:text-ink hover:shadow-[var(--shadow-glow-ai)] focus-visible:text-ink",
            )}
            style={{ left: half + dx, top: half + dy }}
          >
            <Icon aria-hidden className="h-4 w-4" />
            <span className="pointer-events-none absolute top-full mt-1 whitespace-nowrap rounded-md bg-bg-2/90 px-1.5 py-0.5 text-[11px] text-ink">{t(FIGURE_MENU_MSG[a])}</span>
          </button>
        );
      })}
    </div>
  );
}
