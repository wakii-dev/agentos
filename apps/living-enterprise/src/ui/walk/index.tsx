/**
 * Walk-mode controls over the stage (owner 2026-11-07: first person, an employee walking round the
 * company, with movement buttons and more ways to interact). Mounted once by the app shell inside
 * `data-testid="walk-dock"` (bottom centre). In orbit: one entry, "Đi bộ trong công ty". Walking: a
 * glass dock with the movement pad (or a joystick on touch screens), the floor switcher (walks to the
 * lift and rides it), "Về toàn cảnh", and the floor map; the reticle and the actions live in
 * WalkOverlay. Every control writes an intent to the walk store; only the walk rig moves the camera.
 */
import clsx from "clsx";
import { Footprints, Minimize2 } from "lucide-react";
import { FLOORS } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { useWalk } from "@/engine/walkStore";
import { t, useLocale } from "@/i18n";
import { MiniMap } from "./MiniMap";
import { FLOOR_NAME, FLOOR_SHORT, WALK } from "./messages";
import { WalkOverlay } from "./WalkOverlay";
import { WalkPad, WalkStick } from "./WalkPad";

/** Walk up to a colleague's desk in first person (enters walk mode first if needed): HUD radial menu, map pins. */
export function walkTo(id: string): void {
  useWalk.getState().walkTo(id);
}

const GLASS = "pointer-events-auto rounded-2xl border border-line bg-card/80 shadow-2xl backdrop-blur-xl";

function EnterButton() {
  const enter = useWalk((s) => s.enter);
  const intro = useStore((s) => s.intro);
  if (intro !== "done") return null;
  return (
    <button
      type="button"
      onClick={() => enter()}
      data-testid="walk-enter"
      title={t(WALK.enterHint)}
      className={clsx(GLASS, "inline-flex items-center gap-2 rounded-full px-3.5 py-2 text-sm font-medium text-ink transition hover:border-accent hover:bg-card-strong")}
    >
      <Footprints aria-hidden className="h-4 w-4 text-accent" strokeWidth={1.8} />
      {t(WALK.enter)}
    </button>
  );
}

function FloorSwitcher() {
  const floor = useWalk((s) => s.floor);
  const activity = useWalk((s) => s.activity);
  const goToFloor = useWalk((s) => s.goToFloor);
  return (
    <div role="group" aria-label={t(WALK.floors)} className="flex flex-col gap-1">
      {[...FLOORS].reverse().map((f) => {
        const here = f === floor;
        return (
          <button
            key={f}
            type="button"
            aria-pressed={here}
            aria-label={here ? t(WALK.here, { floor: t(FLOOR_NAME[f]) }) : t(WALK.goFloor, { floor: t(FLOOR_NAME[f]) })}
            title={t(FLOOR_NAME[f])}
            disabled={activity === "lift"}
            onClick={() => goToFloor(f)}
            data-testid={`walk-floor-${f}`}
            className={clsx(
              "h-7 min-w-10 rounded-lg border px-2 text-xs font-semibold tabular-nums transition disabled:opacity-60",
              here ? "border-accent bg-accent-soft text-ink" : "border-line text-ink-2 hover:border-line-strong hover:text-ink",
            )}
          >
            {t(FLOOR_SHORT[f])}
          </button>
        );
      })}
    </div>
  );
}

export function WalkControls() {
  useLocale();
  const phase = useWalk((s) => s.phase);
  const exit = useWalk((s) => s.exit);
  if (phase === "idle") return <EnterButton />;
  if (phase !== "walking") return null;
  const coarse = typeof window !== "undefined" && !!window.matchMedia?.("(pointer: coarse)").matches;
  return (
    <>
      <WalkOverlay />
      <section aria-label={t(WALK.dock)} data-testid="walk-controls" className={clsx(GLASS, "flex items-end gap-3 p-2.5 animate-rise")}>
        {coarse ? <WalkStick /> : <WalkPad />}
        <FloorSwitcher />
        <MiniMap />
        <button
          type="button"
          onClick={exit}
          data-testid="walk-exit"
          className="inline-flex h-9 items-center gap-1.5 self-start rounded-xl border border-line px-2.5 text-xs font-medium text-ink-2 transition hover:border-accent hover:text-ink"
        >
          <Minimize2 aria-hidden className="h-3.5 w-3.5" />
          {t(WALK.exit)}
        </button>
      </section>
    </>
  );
}
