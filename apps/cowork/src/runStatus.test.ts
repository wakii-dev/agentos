/**
 * Following the shift: the phase vocabulary and what "parked" means.
 *
 * The vocabulary is read from the CONTRACT
 * (`contracts/schemas/chat-card.schema.json`, emitted from the server's
 * `ai/chat_card_schema.py`) instead of being restated here — a list repeated in
 * a test is a second copy that drifts with the first. That is the bug this file
 * exists for: the server widened `runs.status` with `awaiting_login`
 * (v3-teach-byot O-5, the shift waits for the person it acts for to sign in) and
 * this side kept a seven-value list, so `isChatCard` dropped the card and
 * `isWaitingForPerson` — a comparison against the single value
 * `awaiting_approval` — read a parked shift as "still running" and waited for an
 * event the server had already stopped sending.
 */
import { describe, expect, it } from "vitest";

// Type-only import: erased at runtime, so nothing is loaded from outside this
// bundle — but `tsc --noEmit` still resolves it, which is what turns the
// comparison below into a compiler gate. Same source the BFF consumes
// (`contracts/generated/ts/schemas.ts`, ADR-0067).
import type { ChatCard as ContractChatCard } from "../../../contracts/generated/ts/schemas";

import { RUN_PHASES, type RunPhase, isChatCard } from "./cards";
import {
  PARKED_PHASES,
  TERMINAL_PHASES,
  isTerminal,
  isWaitingForPerson,
  parkedNotice,
  phaseLabel,
} from "./runStatus";

/** `run_status.phase` as the generated contract client declares it. */
type ContractRunPhase = Extract<ContractChatCard, { card: "run_status" }>["phase"];

/** Mutual assignability — `A extends B` alone would pass while a value is missing. */
type Equals<A, B> =
  (<T>() => T extends A ? 1 : 2) extends <T>() => T extends B ? 1 : 2 ? true : false;

describe("run phase vocabulary ↔ contract", () => {
  it("RUN_PHASES is exactly the contract's phase union — checked by the compiler", () => {
    // Red at `npm run typecheck` (not just here) when the two sets differ: the
    // assignment below stops compiling, which is the only way a vocabulary gap
    // gets caught before a card reaches a person.
    const phasesMatchTheContract: Equals<RunPhase, ContractRunPhase> = true;
    expect(phasesMatchTheContract).toBe(true);
    expect(RUN_PHASES).toContain("awaiting_login");
  });

  it("every phase in the vocabulary is accepted on a run_status card", () => {
    for (const phase of RUN_PHASES) {
      // A phase this client does not know makes isChatCard drop the whole card,
      // so the person is never told the shift stopped.
      expect(isChatCard({ card: "run_status", run_id: "run_1", phase }), phase).toBe(true);
    }
  });

  it("a phase outside the vocabulary is still refused", () => {
    expect(isChatCard({ card: "run_status", run_id: "run_1", phase: "awaiting_coffee" })).toBe(false);
  });

  it("every phase has a Vietnamese label — never a raw machine value on screen", () => {
    for (const phase of RUN_PHASES) {
      const label = phaseLabel(phase);
      expect(label.length, phase).toBeGreaterThan(0);
      expect(label, phase).not.toBe(phase);
    }
  });
});

describe("parked vs terminal", () => {
  it("awaiting_login is parked: waiting for a person, not finished", () => {
    expect(isWaitingForPerson("awaiting_login")).toBe(true);
    expect(isTerminal("awaiting_login")).toBe(false);
  });

  it("a shift waiting for a manager is still parked too", () => {
    expect(isWaitingForPerson("awaiting_approval")).toBe(true);
    expect(isTerminal("awaiting_approval")).toBe(false);
  });

  it("parked and terminal never overlap, and both stay inside the vocabulary", () => {
    for (const phase of PARKED_PHASES) {
      expect(TERMINAL_PHASES).not.toContain(phase);
      expect(RUN_PHASES as readonly string[]).toContain(phase);
    }
    for (const phase of TERMINAL_PHASES) {
      expect(RUN_PHASES as readonly string[]).toContain(phase);
    }
  });

  it("a running shift is neither parked nor terminal", () => {
    for (const phase of ["pending", "running"] as RunPhase[]) {
      expect(isWaitingForPerson(phase), phase).toBe(false);
      expect(isTerminal(phase), phase).toBe(false);
    }
  });
});

describe("what the person is told when the shift parks", () => {
  it("a missing login asks THEM to sign in — not 'sent to the manager'", () => {
    const text = parkedNotice("awaiting_login");
    expect(text).toMatch(/đăng nhập/i);
    expect(text).not.toMatch(/duyệt/i);
  });

  it("an approval still says it went to the manager", () => {
    expect(parkedNotice("awaiting_approval")).toMatch(/duyệt/i);
  });

  it("the two park states do not share one sentence", () => {
    expect(parkedNotice("awaiting_login")).not.toBe(parkedNotice("awaiting_approval"));
  });
});
