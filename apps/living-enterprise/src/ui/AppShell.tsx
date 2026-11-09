/**
 * Full-bleed shell (meta-prompt §14): the 3D canvas fills the whole viewport and everything else
 * floats over it as glass. Layers, bottom to top:
 *
 *   stage (z-0) · chrome + contextual panel (z-10) · HUD (z-20) · drawer + intro (z-30) · presentation (z-40)
 *
 * `position: fixed` always opens a stacking context, so overlays live BESIDE the stage, not in it —
 * inside, they could never rise above the chrome. The layers are transparent to the pointer and
 * only the chrome itself takes events, so orbit and click work everywhere else on the stage. The
 * chrome yields to the intro, which has the screen to itself, and dims as a whole (rail included)
 * while the Value Reveal has the stage; "Tiếp tục" brings it back. Presentation Mode keeps it
 * visible and places its card around these pieces by test id (ui/presentation/useChromeRect.ts):
 * nav-rail, header, kpi-bar, timeline-bar, right-panel, worker-profile — renaming one breaks that placement.
 * The scene keeps its tags and banners out of these and of `top-band` (header + KPI rows, full width).
 * Which optional layers show is the display choice (App.tsx, shell/useLayer.tsx); the walk controls
 * live in `walk-dock` at the bottom centre, on the timeline when it shows.
 */
import { useEffect, type ReactNode } from "react";
import clsx from "clsx";
import { useStore } from "@/engine/store";
import { ContextPanel } from "./shell/ContextPanel";
import { Header } from "./shell/Header";
import { NavRail } from "./shell/NavRail";
import { BOTTOM_INSET, MARGIN, PODS_BAND_H, STAGE_LEFT, TOP_BAND_BOTTOM, TOP_INSET, walkDockBottom } from "./shell/layout";
import { useLayer } from "./shell/useLayer";
import { rightInset } from "./shell/useHudSlot";
import { WalkControls } from "@/ui/walk";
import { selectRevealOpen, useReveal } from "./shell/reveal/revealStore";

/** How much of the chrome shows under the reveal: present as context, out of the way of the number. */
const DIMMED = "opacity-15";

export function AppShell({ stage, top, pods, right, bottom, children }: {
  /** The 3D office: fills the viewport, always mounted. */
  stage: ReactNode;
  top: ReactNode;
  /** Legend and team chips under the KPI strip (the Living Office). Lives in the chrome: hidden during the intro. */
  pods?: ReactNode;
  right: ReactNode;
  bottom: ReactNode;
  /** Overlays above the chrome (HUD, drawer, intro, presentation). They position themselves. */
  children: ReactNode;
}) {
  const selectWorker = useStore((s) => s.selectWorker);
  const chromeVisible = useStore((s) => s.intro === "done");
  const demo = useStore((s) => s.mode === "demo");
  const dimmed = useReveal(selectRevealOpen) && demo;
  const timeline = useLayer("timeline");
  const inset = useStore(rightInset);
  // The rail is solid in every display, the calm "watch" one included (final-fix review, overview and floor-0: at 60 % it let the
  // office's people show through it, translucent and cluttered).

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented) selectWorker(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectWorker]);

  return (
    <div data-testid="app-shell" className="fixed inset-0 overflow-hidden bg-bg">
      <main data-testid="stage" className="fixed inset-0 z-0 bg-bg-2">{stage}</main>
      <div
        data-testid="chrome"
        inert={!chromeVisible}
        className={clsx("pointer-events-none fixed inset-0 z-10 transition-opacity duration-500", chromeVisible ? "opacity-100" : "opacity-0")}
        style={{ visibility: chromeVisible ? "visible" : "hidden" }}
      >
        {/* The whole chrome steps back while the reveal is up, the rail included: still there, not in the way. */}
        <div
          data-testid="chrome-dimmable"
          data-dimmed={dimmed ? "true" : "false"}
          inert={dimmed}
          className={clsx("pointer-events-none absolute inset-0 transition-opacity duration-500", dimmed && DIMMED)}
        >
          <Header />
          {/* The whole top band (header row + KPI row), full width: the scene keeps tags and banners out of it,
              including the stage that shows between the pills (src/scene/NameplateProjector reads it by test id). */}
          <div aria-hidden data-testid="top-band" className="pointer-events-none absolute" style={{ left: MARGIN, right: MARGIN, top: MARGIN, height: TOP_BAND_BOTTOM - MARGIN }} />
          <div className="absolute" style={{ left: MARGIN, top: TOP_INSET }}>{top}</div>
          {pods}
          <footer className="absolute inset-x-3 bottom-3">{bottom}</footer>
          <div
            data-testid="nav-rail-slot"
            className="absolute flex items-center"
            style={{ left: MARGIN, top: TOP_BAND_BOTTOM + PODS_BAND_H + 8, bottom: BOTTOM_INSET }}
          >
            <NavRail />
          </div>
        </div>
      </div>
      {/* Walk mode's controls (src/ui/walk), under the command pill and centred on the same stage (CommandBar's dock), panel open or not; they take the pointer themselves. */}
      <div
        data-testid="walk-dock"
        inert={!chromeVisible}
        className="pointer-events-none fixed z-20 flex justify-center"
        style={{ left: STAGE_LEFT, right: inset, bottom: walkDockBottom(timeline), visibility: chromeVisible ? "visible" : "hidden" }}
      >
        <WalkControls />
      </div>
      <ContextPanel>{right}</ContextPanel>
      {children}
    </div>
  );
}
