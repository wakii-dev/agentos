/**
 * Ambient background traffic (`ambient: true` links) never becomes the camera subject, a mission
 * partner, or a speech bubble; mission handoffs still do. Covers the follow camera (followKey), the
 * name-tag speech helper (speechOf) and the profile glance (workNowOf).
 */
import { describe, expect, it } from "vitest";
import type { ActiveLink } from "@/domain/types";
import { selectMission, useStore, type AppState } from "@/engine/store";
import { workNowOf } from "@/ui/profile/glance";
import { followKey } from "./followCamera";
import { isHuman } from "./people";
import { handoffSpeech, speechOf } from "./packets/speech";

const label = { vi: "Gửi 12 hồ sơ", en: "12 files sent" };

function playing(links: ActiveLink[]): AppState {
  const s = useStore.getState();
  return { ...s, mode: "demo", intro: "done", playback: "running", showLinks: true, snapshot: { ...s.snapshot, status: "running", links } } as AppState;
}

describe("ambient links stay out of the mission story", () => {
  const s0 = useStore.getState();
  const digital = s0.workers.filter((w) => !isHuman(w));
  const [a, b] = [digital[0].id, digital[1].id];
  const ambient: ActiveLink = { from: a, to: b, stepId: "ambient:0", progress: 0.1, label, ambient: true };
  const docked: ActiveLink = { ...ambient, progress: 0.5 };
  const mission: ActiveLink = { from: a, to: b, stepId: "mission-step", progress: 0.1, label };

  it("the follow camera never takes an ambient link as its subject", () => {
    const base = followKey(playing([]), 0);
    expect(followKey(playing([ambient]), 0)).toBe(base);
    expect(followKey(playing([docked]), 0)).toBe(base);
    expect(followKey(playing([mission]), 0)).toBe(`handoff|${a}|${b}`);
  });

  it("an ambient link never speaks, a mission handoff does, and an encounter line wins", () => {
    expect(speechOf(playing([ambient]), a, null)).toBeNull();
    expect(speechOf(playing([mission]), a, null)).toEqual(label);
    expect(speechOf(playing([mission]), a, null)).toEqual(handoffSpeech(playing([mission]), a));
    const said = { vi: "Chào", en: "Hi" };
    const pose = { speech: said } as unknown as Parameters<typeof speechOf>[2];
    expect(speechOf(playing([mission]), a, pose)).toBe(said);
  });

  it("an ambient link never names a mission partner in the profile", () => {
    const snap = { ...s0.snapshot, links: [{ ...ambient, to: "w_someone_else" }] };
    expect(workNowOf(selectMission(s0), snap, a).partners).not.toContain("w_someone_else");
  });
});
