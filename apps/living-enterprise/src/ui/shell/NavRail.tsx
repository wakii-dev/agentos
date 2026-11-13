/**
 * Floating icon rail. The label appears as a tooltip on hover or keyboard focus and is always the
 * link's accessible name. The URL `/:view` is the nav source of truth (App.tsx), so items are
 * react-router NavLinks (aria-current comes for free). Re-selecting the current view re-opens its
 * panel, so a closed panel is never more than one obvious click away.
 */
import { NavLink } from "react-router-dom";
import clsx from "clsx";
import { BuildingComplex, Users, Target, Workflow, Gauge, Coins, Cpu, RotateCcwClock, Settings2, type LucideIcon } from "lucide-react";
import { useStore, VIEWS, type View } from "@/engine/store";
import { defineMessages, t, useLocale } from "@/i18n";
import { VIEW_LABEL } from "@/ui/labels";

const ICON: Record<View, LucideIcon> = {
  office: BuildingComplex,
  colleagues: Users,
  mission: Target,
  collaboration: Workflow,
  performance: Gauge,
  economy: Coins,
  tokens: Cpu,
  "time-travel": RotateCcwClock,
  settings: Settings2,
};

const MSG = defineMessages({
  nav: { vi: "Điều hướng chính", en: "Main navigation" },
});

export function NavRail() {
  useLocale();
  const setPanelOpen = useStore((s) => s.setPanelOpen);
  return (
    // Solid, not glass (final-fix review: the office's people showed through the rail, translucent and cluttered). An opaque
    // card reads as chrome over the stage; the shots keep every subject's head right of it (cameraShots.stageLens safe area).
    <nav aria-label={t(MSG.nav)} data-testid="nav-rail" className="pointer-events-auto rounded-2xl border border-line bg-card-solid p-1 shadow-[var(--shadow-card)]">
      <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
        {VIEWS.map((view) => {
          const Icon = ICON[view];
          const label = t(VIEW_LABEL[view]);
          return (
            <li key={view}>
              <NavLink
                to={`/${view}`}
                aria-label={label}
                onClick={() => { if (view !== "office") setPanelOpen(true); }}
                className={({ isActive }) => clsx(
                  "group relative flex h-10 w-10 items-center justify-center rounded-xl transition-colors",
                  isActive ? "bg-accent-soft text-ink" : "text-ink-2 hover:bg-card-2 hover:text-ink",
                )}
              >
                {({ isActive }) => (
                  <>
                    {isActive && <span aria-hidden className="absolute bottom-2 left-0 top-2 w-0.5 rounded-full bg-accent" />}
                    <Icon aria-hidden className="h-[18px] w-[18px] shrink-0" strokeWidth={1.75} />
                    <span
                      aria-hidden
                      data-testid={`nav-tooltip-${view}`}
                      className={clsx(
                        "pointer-events-none absolute left-full top-1/2 z-10 ml-3 -translate-y-1/2 whitespace-nowrap rounded-lg border border-line-strong bg-card-solid px-2.5 py-1 text-xs font-medium text-ink opacity-0 shadow-[var(--shadow-card)] transition-opacity group-focus-visible:opacity-100",
                        !isActive && "group-hover:opacity-100",
                      )}
                    >
                      {label}
                    </span>
                  </>
                )}
              </NavLink>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
