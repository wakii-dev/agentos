/**
 * Starting and stopping "Một ngày trong 60 giây" (spec R-20) through the store's actions only: `startDay`
 * remembers the mission, playback, autopilot and camera and `stopDay` puts them back. The schedule is built
 * once when the replay starts and frozen for it (Live: the feed as read at that moment), and published to
 * engine/dayReplay.ts for whoever follows the replay's clock. What `stopDay` does not hold, the department the
 * camera was on, is kept here and given back first, so the camera ends where `stopDay` puts it.
 */
import type { DepartmentId } from "@/domain/types";
import { DEMO_DAY } from "@/demo/day";
import { selectFeed } from "@/engine/feed";
import { useStore, type AppState } from "@/engine/store";
import { daySchedule, demoReplayDay, liveReplayDay, setActiveReplay, type DaySchedule } from "@/engine/dayReplay";

let demoSchedule: DaySchedule | null = null;
let run: { startedAt: number; schedule: DaySchedule; focused: DepartmentId | null } | null = null;

// Whoever stops the day (stopDayReplay here, or the store when the intro or Presentation takes the stage), its frozen
// schedule goes with it, so the sky stops following a replay that is over.
useStore.subscribe((s) => s.day.playing, (playing) => {
  if (playing || !run) return;
  run = null;
  setActiveReplay(null);
});

/** The schedule for the store as it stands: the scripted day in Demo, today's feed in Live. */
export function scheduleOf(s: AppState, nowMs: number): DaySchedule {
  if (s.mode === "demo") return (demoSchedule ??= daySchedule(demoReplayDay(DEMO_DAY)));
  return daySchedule(liveReplayDay(selectFeed(s), s.liveSummary, nowMs));
}

/** The replay's frozen schedule; built here if another writer started the day through the store. */
export function runOf(s: AppState): { startedAt: number; schedule: DaySchedule } | null {
  const startedAt = s.day.startedAt;
  if (!s.day.playing || startedAt === null) return null;
  if (!run || run.startedAt !== startedAt) {
    run = { startedAt, schedule: scheduleOf(s, startedAt), focused: s.focusedDepartment };
    setActiveReplay(run);
  }
  return run;
}

/** Why the replay cannot start now, or null. */
export function blockedReason(s: Pick<AppState, "presentation" | "commission" | "intro">): "presenting" | "commission" | "intro" | null {
  if (s.intro !== "done") return "intro";
  if (s.presentation.active) return "presenting";
  if (s.commission.phase !== "idle" && s.commission.phase !== "done") return "commission";
  return null;
}

export function startDayReplay(nowMs = Date.now()): void {
  const s = useStore.getState();
  if (s.day.playing || blockedReason(s)) return;
  const focused = s.focusedDepartment;
  s.startDay(nowMs);
  const next = useStore.getState();
  if (next.day.startedAt === null) return;
  run = { startedAt: next.day.startedAt, schedule: scheduleOf(next, nowMs), focused };
  setActiveReplay(run);
}

export function stopDayReplay(): void {
  const s = useStore.getState();
  if (!s.day.playing) return;
  const focused = run?.startedAt === s.day.startedAt ? run.focused : s.focusedDepartment;
  run = null;
  setActiveReplay(null);
  if (s.focusedDepartment !== focused) s.focusDepartment(focused);
  useStore.getState().stopDay();
}

/** "Xem lại": the office goes back as it was, and the day plays again from 08:00. */
export function replayDayAgain(nowMs = Date.now()): void {
  stopDayReplay();
  startDayReplay(nowMs);
}
