/**
 * FE contract tests — MR !394 package 2B, operation 5.
 *
 * The typed client is the ONE consumer-side boundary for the session liveness +
 * remediation contracts, so these tests pin the three properties the UI depends on:
 *
 * 1. closed enums (a value outside the producer's set is rejected, never widened);
 * 2. allow-list parsing = redaction (nothing beyond the declared fields survives, so no
 *    encrypted target blob / storage state / cookie / token can reach a component);
 * 3. the CTA carries the opaque remediation id and nothing else, and the resume route is
 *    always a same-origin relative path.
 */
import { describe, it, expect } from "vitest";
import {
  EVIDENCE_KINDS,
  PROBE_REASONS,
  PROBE_STATUSES,
  RECOMMENDED_ACTIONS,
  REMEDIATION_ACTIONS,
  REMEDIATION_STATES,
  TARGET_SOURCES,
  extractSessionOutcomes,
  isRemediableAction,
  isVerifiedAlive,
  parseProbeOutcome,
  parseRemediationApplyResult,
  parseRunSessionOutcome,
  parseSessionRemediation,
  parseSessionRevokeResult,
  remediationPath,
  safeReturnTo,
  targetCounts,
} from "@/lib/sessionContracts";

const ALIVE = {
  session_key: "sess_bi",
  status: "alive",
  reason: "VERIFIED",
  checked_at: "2026-07-26T09:00:00+00:00",
  target_source: "catalog",
  evidence_kind: "success_pattern",
};

const DEAD_ROW = {
  ...ALIVE,
  status: "dead",
  reason: "EXPIRED",
  evidence_kind: "metadata",
  remediation_id: "rem_1",
  recommended_action: "relogin",
};

const SNAPSHOT = {
  remediation_id: "rem_1",
  action: "relogin",
  state: "pending",
  tenant_id: "t1",
  owner_subject: "finance.lead",
  source_session_key: "sess_old",
  source_system: "bi_report",
  binding_targets: [
    { owner_kind: "recording", recording_id: "rec_1" },
    { owner_kind: "workflow", workflow_scope: "draft", team_session_id: "ts_1", agent_id: "a1", recording_id: null },
    { owner_kind: "workflow", workflow_scope: "published", workflow_id: "wf_1", agent_id: "a2", recording_id: "rec_2" },
    { owner_kind: "agent", agent_id: "a3", service_eligible: true, authorized_by: "lead", bound_by: "lead" },
  ],
  return_to: "/runs/run_9",
  created_at: "2026-07-26T09:00:00+00:00",
  expires_at: "2026-07-26T09:30:00+00:00",
  target_set_hash: "a".repeat(64),
};

describe("closed enums mirror the producer", () => {
  it("exposes exactly the producer's value sets", () => {
    expect([...PROBE_STATUSES]).toEqual(["alive", "dead", "unknown"]);
    expect([...PROBE_REASONS]).toEqual([
      "VERIFIED", "REVOKED", "EXPIRED", "AUTH_REQUIRED", "TIMEOUT",
      "PROBE_UNAVAILABLE", "NAVIGATION_ERROR", "SETTLE_CAP_EXHAUSTED",
      "INVALID_POLICY", "UNPROBEABLE", "NOT_AUTH_GATED",
    ]);
    expect([...TARGET_SOURCES]).toEqual(["catalog", "explicit", "captured", "none"]);
    expect([...EVIDENCE_KINDS]).toEqual([
      "success_pattern", "metadata", "auth_url", "auth_dom", "infra", "auth_delta", "none",
    ]);
    expect([...RECOMMENDED_ACTIONS]).toEqual(["rebind", "relogin", "retry", "configure"]);
    expect([...REMEDIATION_ACTIONS]).toEqual(["rebind", "relogin"]);
    expect([...REMEDIATION_STATES]).toEqual(["pending", "applied", "expired"]);
  });

  it("only rebind/relogin may carry a descriptor", () => {
    expect(isRemediableAction("rebind")).toBe(true);
    expect(isRemediableAction("relogin")).toBe(true);
    expect(isRemediableAction("retry")).toBe(false);
    expect(isRemediableAction("configure")).toBe(false);
  });
});

describe("parseProbeOutcome", () => {
  it("accepts the six required fields", () => {
    expect(parseProbeOutcome(ALIVE)).toEqual(ALIVE);
  });

  it("rejects a value outside a closed enum instead of widening it", () => {
    expect(parseProbeOutcome({ ...ALIVE, status: "maybe" })).toBeNull();
    expect(parseProbeOutcome({ ...ALIVE, reason: "SOMETHING_NEW" })).toBeNull();
    expect(parseProbeOutcome({ ...ALIVE, target_source: "guessed" })).toBeNull();
    expect(parseProbeOutcome({ ...ALIVE, evidence_kind: "screenshot" })).toBeNull();
  });

  it("rejects a missing/blank required field and the legacy boolean shape", () => {
    for (const key of Object.keys(ALIVE)) {
      const partial = { ...ALIVE } as Record<string, unknown>;
      delete partial[key];
      expect(parseProbeOutcome(partial)).toBeNull();
    }
    expect(parseProbeOutcome({ ...ALIVE, session_key: "  " })).toBeNull();
    // The pre-2B envelope (`alive` boolean, nullable reason) is not a ProbeOutcome.
    expect(parseProbeOutcome({ session_key: "s", alive: true, reason: null, checked_at: "t" })).toBeNull();
  });

  it("drops every undeclared field — no target bytes, storage state or secret survives", () => {
    const parsed = parseProbeOutcome({
      ...ALIVE,
      storage_state: { cookies: [{ name: "SESSION", value: "super-secret" }] },
      encrypted: "BASE64CIPHERTEXT",
      target_url: "https://bi.fptshop.com.vn/private",
      token: "tok_123",
    });
    expect(Object.keys(parsed ?? {}).sort()).toEqual([
      "checked_at", "evidence_kind", "reason", "session_key", "status", "target_source",
    ]);
    expect(JSON.stringify(parsed)).not.toMatch(/secret|CIPHERTEXT|tok_123|private/);
  });

  it("isVerifiedAlive requires BOTH alive and VERIFIED", () => {
    expect(isVerifiedAlive(parseProbeOutcome(ALIVE))).toBe(true);
    expect(isVerifiedAlive(parseProbeOutcome({ ...ALIVE, status: "unknown", reason: "TIMEOUT", evidence_kind: "infra" }))).toBe(false);
    expect(isVerifiedAlive(null)).toBe(false);
  });
});

describe("parseRunSessionOutcome / extractSessionOutcomes", () => {
  it("keeps the typed action and the descriptor id", () => {
    expect(parseRunSessionOutcome(DEAD_ROW)).toMatchObject({
      session_key: "sess_bi", status: "dead", reason: "EXPIRED",
      recommended_action: "relogin", remediation_id: "rem_1",
    });
  });

  it("drops a descriptor id a non-remediable action must never carry", () => {
    const row = parseRunSessionOutcome({
      ...ALIVE, status: "unknown", reason: "TIMEOUT", evidence_kind: "infra",
      recommended_action: "retry", remediation_id: "rem_x",
    });
    expect(row?.remediation_id).toBeNull();
    expect(row?.recommended_action).toBe("retry");
  });

  it("rejects an unknown recommended_action", () => {
    expect(parseRunSessionOutcome({ ...DEAD_ROW, recommended_action: "call_support" })).toBeNull();
  });

  it("reads the top-level session_outcomes extension of a 409 problem body", () => {
    const rows = extractSessionOutcomes({
      body: { code: "SESSION_EXPIRED", status: 409, session_outcomes: [DEAD_ROW] },
    });
    expect(rows).toHaveLength(1);
    expect(rows[0].session_key).toBe("sess_bi");
  });

  it("returns [] for any other body — there is no dead_sessions fallback", () => {
    expect(extractSessionOutcomes(null)).toEqual([]);
    expect(extractSessionOutcomes("boom")).toEqual([]);
    expect(extractSessionOutcomes({ body: { code: "OTHER" } })).toEqual([]);
    expect(extractSessionOutcomes({
      body: { dead_sessions: [{ session_key: "k", reason: "expired", name: null, owner: "a", bound_agents: [] }] },
    })).toEqual([]);
  });

  it("skips a malformed row instead of rendering an untyped one", () => {
    const rows = extractSessionOutcomes({
      body: { session_outcomes: [DEAD_ROW, { session_key: "bad" }] },
    });
    expect(rows.map((r) => r.session_key)).toEqual(["sess_bi"]);
  });
});

describe("parseSessionRemediation", () => {
  it("accepts all four target variants and counts them per surface", () => {
    const snapshot = parseSessionRemediation(SNAPSHOT);
    expect(snapshot?.binding_targets).toHaveLength(4);
    expect(targetCounts(snapshot!.binding_targets)).toEqual({
      recordings: 1, workflow_bindings: 2, agent_bindings: 1,
    });
  });

  it("rejects an unknown owner_kind / workflow_scope by dropping the row", () => {
    const snapshot = parseSessionRemediation({
      ...SNAPSHOT,
      binding_targets: [
        { owner_kind: "recording", recording_id: "rec_1" },
        { owner_kind: "schedule", schedule_id: "s1" },
        { owner_kind: "workflow", workflow_scope: "archived", workflow_id: "wf", agent_id: "a" },
      ],
    });
    expect(snapshot?.binding_targets).toEqual([{ owner_kind: "recording", recording_id: "rec_1" }]);
  });

  it("rejects an unusable snapshot (bad action/state, empty target set)", () => {
    expect(parseSessionRemediation({ ...SNAPSHOT, action: "retry" })).toBeNull();
    expect(parseSessionRemediation({ ...SNAPSHOT, state: "consumed" })).toBeNull();
    expect(parseSessionRemediation({ ...SNAPSHOT, binding_targets: [] })).toBeNull();
    expect(parseSessionRemediation({ ...SNAPSHOT, owner_subject: "" })).toBeNull();
  });

  it("never exposes a session blob, ciphertext or the storage state", () => {
    const parsed = parseSessionRemediation({
      ...SNAPSHOT,
      encrypted: "CIPHERTEXT", storage_state: { cookies: ["c"] }, secret: "s3cr3t",
    });
    expect(Object.keys(parsed ?? {}).sort()).toEqual([
      "action", "binding_targets", "created_at", "expires_at", "owner_subject",
      "remediation_id", "return_to", "source_session_key", "source_system", "state",
      "target_set_hash", "tenant_id",
    ]);
    expect(JSON.stringify(parsed)).not.toMatch(/CIPHERTEXT|cookies|s3cr3t/);
  });
});

describe("apply / revoke results", () => {
  it("parses the apply envelope", () => {
    expect(parseRemediationApplyResult({
      remediation_id: "rem_1", state: "applied", destination_session_key: "sess_new",
      updated: { recordings: 1, workflow_bindings: 2, agent_bindings: 0 },
      return_to: "/runs/run_9",
    })).toEqual({
      remediation_id: "rem_1", state: "applied", destination_session_key: "sess_new",
      updated: { recordings: 1, workflow_bindings: 2, agent_bindings: 0 },
      return_to: "/runs/run_9",
    });
  });

  it("rejects an apply envelope that is not the applied state", () => {
    expect(parseRemediationApplyResult({ remediation_id: "r", state: "pending", destination_session_key: "s" }))
      .toBeNull();
  });

  it("parses the revoke envelope, including the proven zero-owner null id", () => {
    expect(parseSessionRevokeResult({ status: "revoked", session_key: "s1", remediation_id: null }))
      .toEqual({ status: "revoked", session_key: "s1", remediation_id: null });
    expect(parseSessionRevokeResult({ status: "revoked", session_key: "s1", remediation_id: "rem_2" })?.remediation_id)
      .toBe("rem_2");
  });
});

describe("routing + resume safety", () => {
  it("the CTA URL carries ONLY the opaque id", () => {
    const url = new URL(remediationPath("rem 1/2"), "https://agentops.test");
    expect(url.pathname).toBe("/sessions");
    expect([...url.searchParams.keys()]).toEqual(["remediation"]);
    expect(url.searchParams.get("remediation")).toBe("rem 1/2");
    for (const forbidden of ["action", "return", "return_to", "owner", "targets", "session_key"]) {
      expect(url.searchParams.has(forbidden)).toBe(false);
    }
  });

  it("safeReturnTo keeps a same-origin relative route and rejects everything else", () => {
    expect(safeReturnTo("/runs/run_9?tab=steps")).toBe("/runs/run_9?tab=steps");
    for (const hostile of [
      "https://evil.test/x", "//evil.test/x", "javascript:alert(1)", "\\\\evil.test",
      "/runs/\u0000", "runs/9", "", null, undefined, 42, `/${"x".repeat(600)}`,
    ]) {
      expect(safeReturnTo(hostile)).toBe("/sessions");
    }
  });
});
