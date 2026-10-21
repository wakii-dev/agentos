/**
 * R-6 (spec teach-recorded-workflow-e2e) from Cowork: the bound recording's
 * steps read-only, and the test replay's result in the person's words.
 */
import { describe, expect, it } from "vitest";

import { describeTestReplay, diffLines, readBoundRecordings, readStepList, readTestReplay } from "./deviceStep";

const VIEW = {
  recording_id: "rec_A",
  version: 3,
  effect: "read",
  skill_id: null,
  status: "draft",
  session_phase_end: 2,
  submit_seq: null,
  suggestions: [{ seq: 4, reason: "repeated_passive" }],
  steps: [
    { seq: 0, action: "navigate", description_auto: "mở trang đăng nhập" },
    { seq: 1, action: "type", value: "pw-must-not-show", sensitive: true, description_auto: "gõ mật khẩu" },
    { seq: 2, action: "type", value: "01/09/2026", description_auto: "gõ ô Từ ngày" },
    { seq: 3, action: "click", description_auto: "bấm Tải xuống", effect: "write" },
    { seq: 4, action: "scroll" },
  ],
};

describe("readStepList", () => {
  it("never shows a sensitive value", () => {
    const list = readStepList(VIEW);
    expect(list?.rows[1]?.value).toBe("••••");
    expect(JSON.stringify(list)).not.toContain("pw-must-not-show");
  });

  it("marks the sign-in boundary, the read/write class and the noise hints", () => {
    const rows = readStepList(VIEW)?.rows ?? [];
    expect(rows[1]?.endsLogin).toBe(true);
    expect(rows[0]?.effect).toBe("read");
    expect(rows[3]?.effect).toBe("write");
    expect(rows[4]?.hint).toBe("repeated_passive");
  });

  it("reads an unclassified recording as write (fail-closed, like the server)", () => {
    const rows = readStepList({ ...VIEW, effect: null, submit_seq: 3 })?.rows ?? [];
    expect(rows[0]?.effect).toBe("write");
    expect(rows[3]?.isSubmit).toBe(true);
  });
});

describe("readBoundRecordings", () => {
  it("keeps only steps that are bound to a recording", () => {
    const rows = readBoundRecordings({ steps: [{ step_key: "fetch_0", recording_id: "rec_A", name: "Tải HĐ", step_count: 14, effect: "read" }, { step_key: "x" }] });
    expect(rows).toEqual([{ stepKey: "fetch_0", recordingId: "rec_A", name: "Tải HĐ", stepCount: 14, effect: "read" }]);
  });
});

describe("test replay result", () => {
  const base = { test_replay_id: "etr_1a2b3c4d", teach_session_id: "ts_1", step_key: "fetch_0", recording_id: "rec_A", recording_version: 3, param_schema_hash: "a".repeat(64), created_at: "x", stale: false };

  it("names the failing step by its number (seq + 1)", () => {
    const replay = readTestReplay({ ...base, verdict: "fail", failed_step_seq: 6, fail_reason: "step_failed" });
    expect(replay && describeTestReplay(replay)).toBe("Không đạt ở bước 7 (step_failed).");
  });

  it("says a passing test is stale once the recording changed", () => {
    const replay = readTestReplay({ ...base, verdict: "pass", stale: true });
    expect(replay && describeTestReplay(replay)).toContain("cần chạy thử lại");
  });

  it("lists the expected ↔ actual diff with the missing columns", () => {
    const replay = readTestReplay({
      ...base,
      verdict: "fail",
      diff: { ok: false, required_columns: { missing: ["Số HĐ"], ok: false }, row_count: { actual: 480, min: 1, max: 50000, ok: true }, account_check: { ok: true, mismatched_keys: [] } },
    });
    const lines = replay ? diffLines(replay) : [];
    expect(lines).toContainEqual({ label: "Thiếu cột: Số HĐ", ok: false });
    expect(lines).toContainEqual({ label: "Số dòng: 480 (cần 1–50000)", ok: true });
    expect(lines).toContainEqual({ label: "Đúng tài khoản", ok: true });
  });
});
