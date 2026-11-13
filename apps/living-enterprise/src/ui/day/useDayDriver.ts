/**
 * Plays the frozen schedule against the store while the day replay runs (spec R-20): every frame the office
 * is put at the schedule's mission and time (store.seek, deterministic, never a faster clock), and at each new
 * segment the camera goes to the moment's subject (followWorker / focusDepartment) or back to the overview.
 * Reduced motion: one cut to the overview at the start, no flight after it, and the counters step per segment.
 * Driven by the wall clock from `day.startedAt`, so the summary lands at 60 s whatever the frame rate; a timer
 * makes sure the last frame happens even if animation frames stop coming.
 */
import { useEffect, useState } from "react";
import { useStore } from "@/engine/store";
import { counterClock, countersAt, lastPlayableMs, officeAt, replayAt, type Counters, type DaySchedule, type ReplayFrame } from "@/engine/dayReplay";
import { COUNTER_KEYS, counterText } from "./format";

export interface DayView {
  frame: ReplayFrame;
  counters: Counters;
  reduced: boolean;
}

function prefersReduced(): boolean {
  return useStore.getState().reducedMotion || (typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
}

function aim(schedule: DaySchedule, segment: number): void {
  const s = useStore.getState();
  const seg = schedule.segments[segment];
  const m = seg.kind === "moment" && seg.moment !== null ? schedule.day.moments[seg.moment] : null;
  if (m?.focus.kind === "worker") s.followWorker(m.focus.id);
  else if (m?.focus.kind === "department") s.focusDepartment(m.focus.id);
  else s.focusDepartment(null);
}

function lastPlayable(missionId: string): number {
  const m = useStore.getState().missions.find((x) => x.id === missionId);
  return m ? lastPlayableMs(m) : 0;
}

/** Drives the office for the replay that started at `startedAt`; returns what the overlay shows. */
export function useDayDriver(schedule: DaySchedule, startedAt: number): DayView {
  const [view, setView] = useState<DayView>(() => {
    const frame = replayAt(schedule, Date.now() - startedAt);
    return { frame, counters: countersAt(schedule.day, frame.clock), reduced: prefersReduced() };
  });

  useEffect(() => {
    const reduced = prefersReduced();
    let raf = 0;
    let lastSegment = -1;
    let lastKey = "";
    let stopped = false;
    if (reduced) useStore.getState().focusDepartment(null);
    const step = () => {
      if (stopped || !useStore.getState().day.playing) return;
      const frame = replayAt(schedule, Date.now() - startedAt);
      const office = officeAt(schedule, frame, lastPlayable);
      if (office) {
        if (useStore.getState().missionId !== office.missionId) useStore.getState().selectMission(office.missionId);
        if (useStore.getState().tMs !== office.tMs) useStore.getState().seek(office.tMs);
      }
      if (frame.segment !== lastSegment) {
        lastSegment = frame.segment;
        if (!reduced) aim(schedule, frame.segment);
      }
      const counters = countersAt(schedule.day, counterClock(schedule, frame, reduced));
      // Re-render only when something on screen changes: the progress bar (4 a second), the minute, the segment, a counter's digits.
      const key = `${frame.segment}|${frame.done}|${Math.floor(frame.elapsedMs / 250)}|${Math.floor(frame.clock / 60_000)}|${COUNTER_KEYS.map((k) => counterText(counters, k)).join("|")}`;
      if (key !== lastKey) { lastKey = key; setView({ frame, counters, reduced }); }
      if (!frame.done) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    const finish = window.setTimeout(step, Math.max(0, schedule.totalMs - (Date.now() - startedAt)) + 20);
    return () => { stopped = true; cancelAnimationFrame(raf); window.clearTimeout(finish); };
  }, [schedule, startedAt]);

  return view;
}
