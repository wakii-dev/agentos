/**
 * "Một ngày trong 60 giây" (spec R-20): the Header button, the strip with the time of day and the three
 * counters while it plays, and the summary card at the end (Xem lại, Đóng). One click plays 08:00–18:00 in
 * 60 s; Stop or Esc puts the office back as it was (mission, playback, camera). Demo replays the scripted day;
 * Live replays today from the platform's runs, N/A where the platform has no number.
 *
 * Mounted: `DayOverlay` in App.tsx. Owner 2026-11-08 (fewer features on the main screen): the day starts from the
 * header's "Thêm" menu (ui/shell/moreFeatures.ts → dayControl); `DayButton` is kept for a header that wants it back. State: `store.day` through dayControl.ts (startDay / stopDay); the schedule and
 * every number: engine/dayReplay.ts.
 */
import { useEffect } from "react";
import clsx from "clsx";
import { Film, Square } from "lucide-react";
import { t, useLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import { Button } from "@/ui/common";
import { TOP_INSET } from "@/ui/shell/layout";
import { blockedReason, replayDayAgain, runOf, startDayReplay, stopDayReplay } from "./dayControl";
import { DayIntro, DayStrip } from "./DayStrip";
import { DaySummary } from "./DaySummary";
import { DAY_MSG as MSG } from "./messages";
import { useDayDriver } from "./useDayDriver";
import type { DaySchedule } from "@/engine/dayReplay";

const BLOCKED = { presenting: MSG.busyPresenting, commission: MSG.busyCommission, intro: MSG.busyIntro } as const;

export function DayButton() {
  useLocale();
  const playing = useStore((s) => s.day.playing);
  const blocked = useStore(blockedReason);
  const label = playing ? t(MSG.buttonStop) : blocked ? t(BLOCKED[blocked]) : t(MSG.buttonLabel);
  return (
    <>
      <span aria-hidden className="mx-0.5 h-4 w-px bg-line" />
      <Button
        size="sm"
        variant="ghost"
        data-testid="day-button"
        aria-label={label}
        title={label}
        aria-pressed={playing}
        disabled={!playing && blocked !== null}
        onClick={() => (playing ? stopDayReplay() : startDayReplay())}
        className={clsx("whitespace-nowrap", playing && "bg-accent-soft text-ink")}
      >
        {playing ? <Square aria-hidden className="h-3.5 w-3.5" /> : <Film aria-hidden className="h-4 w-4" />}
        {t(MSG.button)}
      </Button>
    </>
  );
}

export function DayOverlay() {
  const playing = useStore((s) => s.day.playing);
  const startedAt = useStore((s) => s.day.startedAt);
  if (!playing || startedAt === null) return null;
  const run = runOf(useStore.getState());
  return run ? <Playing key={run.startedAt} schedule={run.schedule} startedAt={run.startedAt} /> : null;
}

function Playing({ schedule, startedAt }: { schedule: DaySchedule; startedAt: number }) {
  useLocale();
  const view = useDayDriver(schedule, startedAt);
  const kind = schedule.segments[view.frame.segment].kind;

  // Esc stops (or closes the summary) from anywhere; capture phase, before a drawer's own Esc.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      stopDayReplay();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  return (
    <div
      role="region"
      aria-label={t(MSG.region)}
      data-testid="day-overlay"
      data-segment={view.frame.segment}
      data-kind={view.frame.done ? "done" : kind}
      data-reduced={view.reduced ? "true" : "false"}
      className="pointer-events-none fixed inset-x-0 z-20 flex justify-center"
      style={{ top: TOP_INSET }}
    >
      <DayStrip view={view} schedule={schedule} onStop={stopDayReplay} />
      {kind === "intro" && !view.frame.done && <DayIntro schedule={schedule} />}
      {view.frame.done && <DaySummary schedule={schedule} counters={view.counters} onReplay={() => replayDayAgain()} onClose={stopDayReplay} />}
    </div>
  );
}
