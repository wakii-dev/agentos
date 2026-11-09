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
