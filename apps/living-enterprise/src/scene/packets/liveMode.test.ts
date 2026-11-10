/**
 * Stage 6A review findings (P1): scripted packets and handoff bubbles are Demo Mode only, and the work-
 * flow display toggle never moves the follow camera. Against the real store and scripted missions.
 */
import { afterEach, describe, expect, it } from "vitest";
import { useStore } from "@/engine/store";
import { DEMO_MISSIONS } from "@/demo/missions";
import { followKey } from "../followCamera";
import { DOCK_AT, missionHandoffsOf, packetsOf, travellingPacket } from "./timeline";
import { handoffSpeech } from "./speech";

const store = () => useStore.getState();

const human = new Set(store().humans.map((h) => h.id));

/** A demo mission and a time at which one of its handoffs, sent by a digital worker, is in flight alone. */
function inFlight() {
  for (const m of DEMO_MISSIONS) {
    const ev = m.events.find((e) => e.type === "handoff" && !human.has(e.from) && !m.events.some((x) => x.type === "handoff" && x !== e && Math.abs(x.t - e.t) < 25_000));
    if (ev && ev.type === "handoff") return { mission: m, t: ev.t + 600, from: ev.from };
  }
  throw new Error("no demo mission with a lone handoff");
}

afterEach(() => {
  const s = store();
  s.setMode("demo");
  if (!s.showLinks) s.toggle("showLinks");
  s.reset();
});

describe("Live Mode shows no scripted work", () => {
  it("demo shows the handoff as a packet and a bubble; after setMode('live') there is no packet, no bubble and no link", () => {
    const { mission, t, from } = inFlight();
    store().startMission(mission.id);
    store().seek(t);
    expect(packetsOf(store()).length).toBeGreaterThan(0);
    expect(missionHandoffsOf(store()).length).toBeGreaterThan(0);
    expect(handoffSpeech(store(), from)).not.toBeNull();

    store().setMode("live");
    const live = store();
    expect(live.snapshot.links).toEqual([]);
    expect(live.playback).toBe("idle");
    expect(live.tMs).toBe(0);
    expect(packetsOf(live)).toEqual([]);
    expect(missionHandoffsOf(live)).toEqual([]);
    expect(handoffSpeech(live, from)).toBeNull();
    // Nothing comes back while Live Mode stays: the clock does not run a scripted mission.
    live.tick(5_000);
    expect(store().snapshot.links).toEqual([]);
  });

  it("the timeline answers nothing for a Live Mode state even when links are present", () => {
    const { mission, t } = inFlight();
    store().startMission(mission.id);
    store().seek(t);
    const demo = store();
    const asLive = { ...demo, mode: "live" as const };
    expect(demo.snapshot.links.length).toBeGreaterThan(0);
    expect(packetsOf(asLive)).toEqual([]);
    expect(travellingPacket(asLive)).toBeNull();
  });
});

describe("the work-flow toggle never moves the follow camera", () => {
  it("names the same shot with packets shown and hidden, while the packet travels and after it docks", () => {
    const { mission, t } = inFlight();
    store().setIntro("done");
    store().giveMission(mission.id, "");
    store().advanceCommission("running");
    for (const at of [t, t + (DOCK_AT + 0.1) * 20_000]) {
      store().seek(at);
      useStore.setState({ playback: "running" });
      const shown = followKey(store(), 0);
      store().toggle("showLinks");
      expect(store().showLinks).toBe(false);
      const hidden = followKey(store(), 0);
      store().toggle("showLinks");
      expect(shown).not.toBeNull();
      expect(hidden).toBe(shown);
    }
  });
});
