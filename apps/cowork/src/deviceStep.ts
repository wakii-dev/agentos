/**
 * A machine step of the teach draft, seen from Cowork (spec
 * teach-recorded-workflow-e2e R-6, D-3 "Màn Cowork"): which recording the step
 * is bound to, its recorded steps (READ-ONLY here — the one step editor is the
 * Portal's `StepEditorTable`, ADR recording-step-list-not-opchain-surface), and
 * the result of "Chạy thử".
 *
 * Pure readers: every payload comes from the host as `unknown` and is narrowed
 * here, so a field the server renames shows up as a red test, not a blank cell.
 */
import type { components } from "../../../contracts/generated/ts/openapi";

type Schemas = components["schemas"];
export type TestReplay = Schemas["DeviceTestReplay"];
export type NoiseReason = Schemas["RecordingStepNoiseHint"]["reason"];

/** One machine step with the recording bound to it (`GET /devices/recordings/sessions/{id}`). */
export type BoundRecording = {
  readonly stepKey: string;
  readonly recordingId: string;
  readonly name: string;
  readonly stepCount: number;
  /** `null` = not classified ⇒ treated as write (fail-closed, MCP R-13). */
  readonly effect: "read" | "write" | null;
};

export function readBoundRecordings(payload: unknown): BoundRecording[] {
  const steps = (payload as { steps?: unknown } | null)?.steps;
  if (!Array.isArray(steps)) return [];
  return steps.flatMap((row: unknown) => {
    const r = row as Record<string, unknown>;
    if (typeof r?.step_key !== "string" || typeof r.recording_id !== "string") return [];
    return [{
      stepKey: r.step_key,
      recordingId: r.recording_id,
      name: typeof r.name === "string" && r.name.trim() ? r.name.trim() : r.step_key,
      stepCount: typeof r.step_count === "number" ? r.step_count : 0,
      effect: r.effect === "read" || r.effect === "write" ? r.effect : null,
    }];
  });
}

/** One row of the read-only step list. A sensitive value is never shown. */
export type StepRow = {
  readonly seq: number;
  readonly action: string;
  readonly description: string;
  readonly value: string | null;
  readonly effect: "read" | "write";
  readonly isSubmit: boolean;
  /** Last step of the sign-in phase (`session_phase_end`). */
  readonly endsLogin: boolean;
  readonly hint: NoiseReason | null;
};

export type StepList = {
  readonly recordingId: string;
  readonly version: number | null;
  readonly effect: "read" | "write" | null;
  readonly rows: readonly StepRow[];
};

export function readStepList(payload: unknown): StepList | null {
  const v = payload as Partial<Schemas["RecordingStepsView"]> | null;
  if (!v || typeof v.recording_id !== "string" || !Array.isArray(v.steps)) return null;
  const hints = new Map((v.suggestions ?? []).map((h) => [h.seq, h.reason]));
  const recordingEffect = v.effect === "read" || v.effect === "write" ? v.effect : null;
  const rows = v.steps.flatMap((raw, index): StepRow[] => {
    const s = raw as Record<string, unknown>;
    if (typeof s.seq !== "number" || typeof s.action !== "string") return [];
    const sensitive = s.sensitive === true;
    const value = !sensitive && typeof s.value === "string" && s.value ? s.value : null;
    const description = typeof s.description_auto === "string" ? s.description_auto : "";
    // Unclassified reads as write: the same fail-closed rule the server applies.
    const effect = s.effect === "read" || (s.effect === undefined && recordingEffect === "read") ? "read" : "write";
    return [{
      seq: s.seq,
      action: s.action,
      description,
      value: sensitive ? "••••" : value,
      effect,
      isSubmit: v.submit_seq === s.seq,
      endsLogin: v.session_phase_end != null && index + 1 === v.session_phase_end,
      hint: hints.get(s.seq) ?? null,
    }];
  });
  return { recordingId: v.recording_id, version: v.version ?? null, effect: recordingEffect, rows };
}

const NOISE_LABEL: Record<NoiseReason, string> = {
  repeated_passive: "có vẻ là nhiễu (lặp lại)",
  duplicate_click: "bấm trùng",
  click_no_effect: "bấm không đổi gì",
  after_last_download: "sau lần tải cuối",
  typed_then_cleared: "gõ rồi xoá",
};

export function noiseLabel(reason: NoiseReason): string {
  return NOISE_LABEL[reason];
}

export function readTestReplay(payload: unknown): TestReplay | null {
  const t = payload as Partial<TestReplay> | null;
  if (!t || typeof t.test_replay_id !== "string" || typeof t.verdict !== "string") return null;
  return t as TestReplay;
}

/** The headline of a test replay, in the person's words. */
export function describeTestReplay(t: TestReplay): string {
  switch (t.verdict) {
    case "pending":
      return "Đang chạy thử trên máy…";
    case "pass":
      return t.stale ? "Đạt — nhưng bản ghi đã đổi sau lần thử này, cần chạy thử lại." : "Chạy thử đạt.";
    case "fail":
      return t.failed_step_seq != null
        ? `Không đạt ở bước ${t.failed_step_seq + 1}${t.fail_reason ? ` (${t.fail_reason})` : ""}.`
        : `Không đạt${t.fail_reason ? ` (${t.fail_reason})` : ""}.`;
    case "error":
      return `Không chạy được tới kết quả${t.fail_reason ? ` (${t.fail_reason})` : ""}.`;
  }
}

/** Expected ↔ actual, one line per declared check; `ok: false` lines are the diff. */
export function diffLines(t: TestReplay): { readonly label: string; readonly ok: boolean }[] {
  const d = t.diff;
  if (!d) return [];
  const out: { label: string; ok: boolean }[] = [];
  if (d.file_kind) {
    out.push({ label: `Loại file: ${d.file_kind.actual ?? "?"} (cần ${d.file_kind.expected ?? "?"})`, ok: d.file_kind.ok !== false });
  }
  if (d.required_columns) {
    const missing = d.required_columns.missing ?? [];
    out.push({ label: missing.length ? `Thiếu cột: ${missing.join(", ")}` : "Đủ cột bắt buộc", ok: d.required_columns.ok !== false && missing.length === 0 });
  }
  if (d.row_count) {
    const { actual, min, max, ok } = d.row_count;
    const range = min != null || max != null ? ` (cần ${min ?? "…"}–${max ?? "…"})` : "";
    out.push({ label: `Số dòng: ${actual ?? "?"}${range}`, ok: ok !== false });
  }
  if (d.account_check) {
    const bad = d.account_check.mismatched_keys ?? [];
    out.push({ label: bad.length ? `Sai tài khoản: ${bad.join(", ")}` : "Đúng tài khoản", ok: d.account_check.ok !== false && bad.length === 0 });
  }
  return out;
}
