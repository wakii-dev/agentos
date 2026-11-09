// @vitest-environment node
/**
 * Scene speech bubbles wait for the intro (intro-2 review): while the tour plays (pending or playing) nobody speaks,
 * an encounter's line and a mission handoff's alike, and every bubble reader asks `speechOf`. Once it is done, the
 * same moment speaks again.
 */
import { describe, expect, it } from "vitest";
import type { ActiveLink } from "@/domain/types";
import { useStore, type AppState } from "@/engine/store";
import type { WorkerPose } from "../encounterPose";
import { isHuman } from "../people";
import { DOCK_AT, LONG_LINE_M } from "./timeline";
import { handoffSpeech, speechOf } from "./speech";

const label = { vi: "Gửi 12 hồ sơ", en: "12 files sent" };

describe("speech while the intro plays", () => {
  const s0 = useStore.getState();
  const [a, b] = s0.workers.filter((w) => !isHuman(w)).map((w) => w.id);
  const link: ActiveLink = { from: a, to: b, stepId: "mission-step", progress: 0.1, label };
  const at = (intro: AppState["intro"]): AppState => ({ ...s0, mode: "demo", intro, playback: "running", snapshot: { ...s0.snapshot, status: "running", links: [link] } }) as AppState;
  const talking = { speech: { vi: "Chào", en: "Hi" } } as unknown as WorkerPose;

  it("says nothing, handoff line or encounter line, until the intro is done", () => {
    for (const intro of ["pending", "playing"] as const) {
      expect(speechOf(at(intro), a, null), intro).toBeNull();
      expect(speechOf(at(intro), a, talking), intro).toBeNull();
    }
    // The moment itself still has its line: the handoff says it once the tour is over.
    expect(handoffSpeech(at("playing"), a)).toEqual(label);
    expect(speechOf(at("done"), a, null)).toEqual(label);
    expect(speechOf(at("done"), a, talking)).toEqual(talking.speech);
  });
});

// Review (look/follow): on a long handoff the follow camera is on the receiver, and the bubble was on a far speck.
describe("speech on a handoff filmed from its receiver", () => {
  const s0 = useStore.getState();
  const floorOfW = (id: string) => s0.workers.find((w) => w.id === id)!.workstation.position;
  const apart = (a: string, b: string) => Math.hypot(floorOfW(a)[0] - floorOfW(b)[0], floorOfW(a)[2] - floorOfW(b)[2]);
  const same = (a: string, b: string) => floorOfW(a)[1] === floorOfW(b)[1];
  const ids = s0.workers.filter((w) => !isHuman(w)).map((w) => w.id);
  const pairs = ids.flatMap((a) => ids.map((b) => [a, b] as const));
  const [farA, farB] = pairs.find(([a, b]) => same(a, b) && apart(a, b) > LONG_LINE_M)!;
  const [nearA, nearB] = pairs.find(([a, b]) => a !== b && same(a, b) && apart(a, b) <= LONG_LINE_M)!;
  const at = (from: string, to: string, progress: number, preset: AppState["camera"]["preset"] = "follow-workflow"): AppState => ({ ...s0, camera: { ...s0.camera, preset }, mode: "demo", intro: "done", playback: "running", snapshot: { ...s0.snapshot, status: "running", links: [{ from, to, stepId: "mission-step", progress, label }] } }) as AppState;

  it("gives the opening line to the receiver in frame, in their own words, and keeps the far sender quiet, an encounter's line too", () => {
    const s = at(farA, farB, 0.1);
    const talking = { speech: { vi: "Chào", en: "Hi" } } as unknown as WorkerPose;
    expect(speechOf(s, farA, null)).toBeNull();
    expect(speechOf(s, farA, talking)).toBeNull();
    const line = speechOf(s, farB, null);
    expect(line?.vi).toContain("12 hồ sơ");
    expect(line?.vi).toMatch(/^Em nhận/);
    expect(speechOf(s, farB, null), "one object per label: a bubble reader compares by identity").toBe(line);
  });

  it("answers on docking as ever", () => {
    const docked = at(farA, farB, DOCK_AT + 0.05);
    expect(speechOf(docked, farB, null)).toEqual(handoffSpeech(docked, farB));
    expect(speechOf(docked, farB, null)).not.toBeNull();
  });

  it("leaves the sender their line over a short line, and off the follow camera", () => {
    expect(speechOf(at(nearA, nearB, 0.1), nearA, null)).toEqual(label);
    expect(speechOf(at(farA, farB, 0.1, "executive-overview"), farA, null)).toEqual(label);
  });
});
