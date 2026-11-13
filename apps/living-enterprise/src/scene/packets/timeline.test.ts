import { describe, expect, it } from "vitest";
import type { ActiveLink } from "@/domain/types";
import { BADGE_END, DOCK_AT, DOCK_END, MAX_AMBIENT, MAX_PACKETS, STAGGER_STEP, landingPulse, packetPhase, packetsFrom, packetsOf, travellingPacket } from "./timeline";
import { handoffSpeech, ACK_END, SAY_END } from "./speech";
import { ACKS } from "./title";

const link = (from: string, to: string, progress: number, extra: Partial<ActiveLink> = {}): ActiveLink => ({ from, to, stepId: `${from}-${to}`, progress, ...extra });
const NOBODY = new Set<string>();
const state = (links: ActiveLink[], showLinks = true, humans: { id: string }[] = []) =>
  ({ mode: "demo", playback: "running", display: { workFlow: showLinks }, humans, snapshot: { links } }) as unknown as Parameters<typeof packetsOf>[0];

describe("which links become packets", () => {
  it("never a packet from a person", () => {
    const out = packetsFrom([link("h_1", "w_a", 0.2), link("w_b", "w_a", 0.2)], new Set(["h_1"]));
    expect(out.map((p) => p.link.from)).toEqual(["w_b"]);
  });

  it("no background packet once the mission has finished: nothing hangs mid-air under the Value Reveal", () => {
    const links = [link("w_a", "w_b", 0.2), link("w_c", "w_d", 0.3, { ambient: true })];
    const running = state(links);
    expect(packetsOf(running).some((p) => p.ambient)).toBe(true);
    const finished = { ...running, playback: "finished" } as typeof running;
    expect(packetsOf(finished).map((p) => p.key)).toEqual(packetsOf(running).filter((p) => !p.ambient).map((p) => p.key));
    expect(packetsOf(finished, true).some((p) => p.ambient)).toBe(false);
  });

  it("nothing when the work flow is switched off", () => {
    expect(packetsOf(state([link("w_a", "w_b", 0.2)], false))).toEqual([]);
  });

  it("mission first, ambient capped, never more than MAX_PACKETS in all", () => {
    const links = [
      ...Array.from({ length: 20 }, (_, i) => link(`w_x${i}`, `w_y${i}`, 0.3, { ambient: true })),
      ...Array.from({ length: 4 }, (_, i) => link(`w_m${i}`, `w_n${i}`, 0.3)),
    ];
    const out = packetsFrom(links, NOBODY);
    expect(out.length).toBeLessThanOrEqual(MAX_PACKETS);
    expect(out.slice(0, 4).every((p) => !p.ambient)).toBe(true);
    expect(out.filter((p) => p.ambient).length).toBe(Math.min(MAX_AMBIENT, MAX_PACKETS - 4));
    const lite = packetsOf(state(links), true);
    expect(lite.filter((p) => p.ambient).length).toBeLessThan(out.filter((p) => p.ambient).length);
    expect(lite.filter((p) => !p.ambient).length).toBe(4);
  });

  it("a fan-out from one sender leaves ~150 ms apart, in the script's order", () => {
    const p = 0.2;
    const out = packetsFrom([link("w_c", "w_1", p), link("w_c", "w_2", p), link("w_c", "w_3", p), link("w_d", "w_4", p)], NOBODY);
    const byTo = Object.fromEntries(out.map((x) => [x.link.to, x]));
    expect(byTo.w_1.delay).toBe(0);
    expect(byTo.w_2.delay).toBeCloseTo(STAGGER_STEP);
    expect(byTo.w_3.delay).toBeCloseTo(2 * STAGGER_STEP);
    expect(byTo.w_4.delay).toBe(0);
    expect(byTo.w_1.local).toBeGreaterThan(byTo.w_2.local);
    expect(byTo.w_2.local).toBeGreaterThan(byTo.w_3.local);
    // 150 ms of real time at the default 4× of a 20 s link.
    expect(STAGGER_STEP).toBeCloseTo(0.03);
  });

  it("a staggered packet is not shown before its turn", () => {
    const out = packetsFrom([link("w_c", "w_1", 0.01), link("w_c", "w_2", 0.01)], NOBODY);
    expect(out.map((x) => x.link.to)).toEqual(["w_1"]);
  });

  it("links from one sender at different moments are not staggered", () => {
    const out = packetsFrom([link("w_c", "w_1", 0.5), link("w_c", "w_2", 0.1)], NOBODY);
    expect(out.every((x) => x.delay === 0)).toBe(true);
  });
});

describe("a packet's life", () => {
  it("rises, travels to the receiver, docks, then shows the inbox badge", () => {
    const rise = packetPhase(0.02, false);
    expect(rise.u).toBe(0);
    expect(rise.lift).toBeGreaterThan(0);
    expect(rise.lift).toBeLessThan(1);
    const mid = packetPhase((DOCK_AT + 0.05) / 2, false);
    expect(mid.travelling).toBe(true);
    expect(mid.u).toBeGreaterThan(0.2);
    expect(mid.u).toBeLessThan(0.8);
    expect(mid.badge).toBe(0);
    const docking = packetPhase((DOCK_AT + DOCK_END) / 2, false);
    expect(docking.u).toBe(1);
    expect(docking.travelling).toBe(false);
    expect(docking.dock).toBeGreaterThan(0);
    expect(docking.flash).toBeGreaterThan(0);
    expect(docking.badge).toBeGreaterThan(0);
    const after = packetPhase(DOCK_END + 0.05, false);
    expect(after.shown).toBe(false);
    expect(after.badge).toBeGreaterThan(0);
    expect(packetPhase(BADGE_END + 0.01, false).badge).toBe(0);
  });

  it("u never goes backwards", () => {
    let last = -1;
    for (let p = 0; p <= 1; p += 0.01) { const u = packetPhase(p, false).u; expect(u).toBeGreaterThanOrEqual(last); last = u; }
  });

  it("reduced motion: no travel, the packet fades in at the receiver, nothing pulses", () => {
    for (let p = 0; p <= 1; p += 0.02) {
      const ph = packetPhase(p, true);
      expect(ph.u).toBe(1);
      expect(ph.travelling).toBe(false);
      expect(ph.dock).toBe(0);
      if (ph.flash > 0) expect(ph.flash).toBe(0.6);
    }
    expect(packetPhase(0, true).opacity).toBe(0);
    expect(packetPhase(0.1, true).opacity).toBe(1);
  });

  it("the landing pulse starts at docking and ends", () => {
    expect(landingPulse(DOCK_AT - 0.01)).toBe(0);
    expect(landingPulse(DOCK_AT)).toBe(1);
    expect(landingPulse(0.99)).toBe(0);
  });

  it("the camera rides with the mission packet that left first; ambient never takes it", () => {
    expect(travellingPacket(state([link("w_a", "w_b", 0.2, { ambient: true })]))).toBeNull();
    const s = state([link("w_a", "w_b", 0.05), link("w_e", "w_f", 0.3), link("w_g", "w_h", 0.6)]);
    expect(travellingPacket(s)?.link.to).toBe("w_f");
  });
});

describe("what a handoff says", () => {
  const label = { vi: "Đợt này 12 ticket BHXH, kiểm tra giúp nhé.", en: "12 BHXH tickets this round. Please check." };
  it("the sender says the label at departure, the receiver acknowledges on docking", () => {
    expect(handoffSpeech(state([link("w_a", "w_b", 0.05, { label })]), "w_a")).toEqual(label);
    expect(handoffSpeech(state([link("w_a", "w_b", SAY_END + 0.01, { label })]), "w_a")).toBeNull();
    expect(handoffSpeech(state([link("w_a", "w_b", 0.1, { label })]), "w_b")).toBeNull();
    const ack = handoffSpeech(state([link("w_a", "w_b", DOCK_AT + 0.05, { label })]), "w_b");
    expect(ACKS).toContain(ack);
    expect(handoffSpeech(state([link("w_a", "w_b", ACK_END + 0.01, { label })]), "w_b")).toBeNull();
  });

  it("stays when the work flow is off; ambient traffic never speaks", () => {
    expect(handoffSpeech(state([link("w_a", "w_b", 0.05, { label })], false), "w_a")).toEqual(label);
    expect(handoffSpeech(state([link("w_a", "w_b", 0.05, { label, ambient: true })]), "w_a")).toBeNull();
    expect(handoffSpeech(state([link("w_a", "w_b", DOCK_AT + 0.05, { label, ambient: true })]), "w_b")).toBeNull();
  });
});
