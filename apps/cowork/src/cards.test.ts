import { describe, expect, it } from "vitest";

import { CHAT_CARD_KINDS, isChatCard } from "./cards";
import { SAMPLES } from "./test/samples";

describe("isChatCard", () => {
  it("accepts every one of the nine documented kinds", () => {
    for (const kind of CHAT_CARD_KINDS) {
      expect(isChatCard(SAMPLES[kind]), kind).toBe(true);
    }
  });

  it("rejects anything that is not a card", () => {
    for (const value of [null, undefined, 42, "thinking", [], {}, { card: 7 }]) {
      expect(isChatCard(value)).toBe(false);
    }
  });

  it("rejects a known kind whose required member is missing", () => {
    expect(isChatCard({ card: "citation", title: "no doc id" })).toBe(false);
    expect(isChatCard({ card: "run_status", run_id: "r", phase: "not_a_phase" })).toBe(false);
    expect(isChatCard({ card: "form", form_id: "f", plan_hash: "h", fields: [{}] })).toBe(false);
  });
});
