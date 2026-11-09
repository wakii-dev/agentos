/**
 * Starting and stopping the day replay through the store (ui/day/dayControl.ts, spec R-20): stopping puts the
 * mission, playback, autopilot, camera and the focused department back; it cannot start over a running mission.
 */
import { afterEach, describe, expect, it } from "vitest";
import { useStore } from "@/engine/store";
import { useWalk } from "@/engine/walkStore";
import { activeReplayHour, DAY_REPLAY_MS } from "@/engine/dayReplay";
import { blockedReason, replayDayAgain, runOf, startDayReplay, stopDayReplay } from "./dayControl";

const initial = useStore.getState();
const initialWalk = useWalk.getState();
afterEach(() => { stopDayReplay(); useStore.setState(initial, true); useWalk.setState(initialWalk, true); });

describe("dayControl", () => {
  it("start remembers the office, stop gives it back exactly (mission, time, playback, autopilot, camera, department)", () => {
    const s = useStore.getState();
    s.setIntro("done");
    s.selectMission("m_hr");
    useStore.getState().seek(123_000);
    useStore.getState().focusDepartment("legal");
    const before = useStore.getState();
    startDayReplay(1_000);
    expect(useStore.getState().day).toMatchObject({ playing: true, startedAt: 1_000 });
    expect(runOf(useStore.getState())?.schedule.totalMs).toBe(DAY_REPLAY_MS);
    expect(activeReplayHour(1_000)).toBeCloseTo(8, 9);
    // The replay moves the office around.
    useStore.getState().selectMission("m_today");
    useStore.getState().seek(5_000);
    useStore.getState().focusDepartment("finance");
    stopDayReplay();
    const after = useStore.getState();
    expect(after.day.playing).toBe(false);
    expect({ m: after.missionId, t: after.tMs, p: after.playback, a: after.autoPilot, f: after.focusedDepartment }).toEqual({ m: before.missionId, t: before.tMs, p: before.playback, a: before.autoPilot, f: "legal" });
    expect({ ...after.camera, seq: 0 }).toEqual({ ...before.camera, seq: 0 });
    expect(activeReplayHour(2_000)).toBeNull();
  });

  it("'Xem lại' plays again from 08:00 and still returns to the office as it was before the first play", () => {
    useStore.getState().setIntro("done");
    useStore.getState().selectMission("m_finance");
    const before = useStore.getState().missionId;
    startDayReplay(1_000);
    useStore.getState().selectMission("m_today");
    replayDayAgain(9_000);
    expect(useStore.getState().day).toMatchObject({ playing: true, startedAt: 9_000 });
    stopDayReplay();
    expect(useStore.getState().missionId).toBe(before);
  });

  it("does not start under the intro, during Presentation Mode, or over a mission being given", () => {
    const base = { intro: "done" as const, presentation: { active: false, scene: 0 }, commission: { ...initial.commission, phase: "idle" as const } };
    expect(blockedReason(base)).toBeNull();
    expect(blockedReason({ ...base, intro: "playing" })).toBe("intro");
    expect(blockedReason({ ...base, presentation: { active: true, scene: 1 } })).toBe("presenting");
    expect(blockedReason({ ...base, commission: { ...base.commission, phase: "running" } })).toBe("commission");
    expect(blockedReason({ ...base, commission: { ...base.commission, phase: "done" } })).toBeNull();
    useStore.getState().setIntro("pending");
    startDayReplay(1_000);
    expect(useStore.getState().day.playing).toBe(false);
  });

  it("the intro or Presentation takes the stage: the day stops first, its schedule is dropped, walk mode ends", () => {
    for (const take of [
      () => useStore.getState().setIntro("pending"),
      () => useStore.getState().setPresentation({ active: true, scene: 0 }),
    ]) {
      useStore.setState(initial, true);
      useStore.getState().setIntro("done");
      useStore.getState().selectMission("m_hr");
      const before = useStore.getState().missionId;
      startDayReplay(1_000);
      useStore.getState().selectMission("m_today");
      useWalk.getState().enter(1);
      expect(useWalk.getState().phase).toBe("entering");
      take();
      const s = useStore.getState();
      expect(s.day.playing).toBe(false);
      expect(s.missionId).toBe(before);
      expect(activeReplayHour(2_000)).toBeNull();
      expect(useWalk.getState()).toMatchObject({ phase: "idle", mode: "orbit", viewFloor: null });
    }
  });

  it("the replay gives back the executive's commission and the approvals they granted", () => {
    const s = useStore.getState();
    s.setIntro("done");
    s.giveMission("m_today", "kiểm tra");
    useStore.getState().advanceCommission("running");
    useStore.getState().grantApproval("s_approve");
    // A commission under way blocks the replay; the store's own startDay is what another writer would call.
    const before = useStore.getState();
    useStore.getState().startDay(1_000);
    useStore.getState().selectMission("m_hr");
    expect(useStore.getState().commission.phase).toBe("idle");
    useStore.getState().stopDay();
    const after = useStore.getState();
    expect(after.commission).toEqual(before.commission);
    expect(after.approvalsGranted).toEqual(["s_approve"]);
  });
});
