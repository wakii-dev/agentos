/**
 * Bài dạy theo vòng thầy–trò (spec `teach-compose-v2` R-17…R-28, R-33; hợp đồng D-29 + D-32) —
 * typed client của các cửa `/teach/{id}/lesson…` (core, `routes_teach_lesson.py`, T-22).
 *
 * Kiểu ở đây là **bản sao tay** của `contracts/schemas/teach-skill-loop.schema.json`
 * (`TeachSkillLoop` = LoopView và các `$defs` nó dùng): ui-v2 không import
 * `contracts/generated/ts` (image chỉ build từ `services/ui-v2`). `teachLessonApi.test.ts` so
 * từng vốn từ + tên trường với client TS SINH RA ⇒ lệch hợp đồng là test đỏ (rules §8.5).
 *
 * Luật cửa (D-29 · D-32):
 *   • Mọi cửa trả **LoopView** đầy đủ — Portal nạp nó vào `teachLessonReducer` (INV-1), không
 *     tự suy state bài dạy. Trạng thái bền nằm ở server (`process_ir.loop`), KHÔNG ở trình
 *     duyệt (R-28: không localStorage/sessionStorage).
 *   • Ghi kèm `expect_version` = `draft_version` của LoopView đang thấy. Cửa kia ghi trước ⇒ 409
 *     `DRAFT_VERSION_STALE` ⇒ nạp lại (`isLessonStale`), không ghi đè im lặng.
 *   • Không có cửa sửa thao tác/tham số (INV-2): lời sửa đi qua hội thoại (`/teach/{id}/chat`).
 *
 * Mọi request qua `lib/http.ts::call` (base `/bff/api`) — §3.7 cấm raw `fetch`.
 */
import { api } from "@/lib/api";
import { ApiError, call } from "@/lib/http";

// ── Vốn từ (enum) — bản sao `TeachSkillLoop*` / `ProcessIrSkill*` ────────────────────────

export const LESSON_PHASES = ["plan", "skills", "wiring", "exam", "ready"] as const;
export type TeachLessonPhase = (typeof LESSON_PHASES)[number];

export const SKILL_KINDS = [
  "source", "clean", "merge_concat", "join", "aggregate", "reconcile", "output", "notification",
] as const;
export type TeachSkillKind = (typeof SKILL_KINDS)[number];

export const SKILL_STATES = ["proposed", "testing", "locked"] as const;
export type TeachSkillState = (typeof SKILL_STATES)[number];

export const STALE_REASONS = ["unlocked", "upstream_changed", "wiring_changed"] as const;
export type TeachSkillStaleReason = (typeof STALE_REASONS)[number];

export const TEST_RESULTS = ["pass", "fail", "no_rows", "pending", "no_effect", "explain_mismatch"] as const;
export type TeachSkillTestResult = (typeof TEST_RESULTS)[number];

export const ROW_OUTCOMES = [
  "kept", "dropped", "changed", "added", "match", "mismatch", "missing_left", "missing_right",
] as const;
export type TeachRowOutcome = (typeof ROW_OUTCOMES)[number];

export const WIRING_SOURCES = ["grammar", "llm", "tim"] as const;
export type TeachWiringSource = (typeof WIRING_SOURCES)[number];

export const WIRING_CHECK_CODES = [
  "no_cycle", "columns_available", "join_keys_present", "reconcile_sides", "reaches_output", "approval_target",
] as const;
export type TeachWiringCheckCode = (typeof WIRING_CHECK_CODES)[number];

export const EXAM_VERDICTS = ["pass", "fail", "key_error"] as const;
export type TeachExamVerdict = (typeof EXAM_VERDICTS)[number];

// ── Hình LoopView (D-29) ─────────────────────────────────────────────────────────────────

export type TeachCell = string | number | boolean | null;
export type TeachReasonValue = TeachCell | TeachCell[];

/** `ProcessIrQuestion` — câu hỏi gắn đúng một phần tử. */
export interface TeachLessonQuestion {
  id: string;
  element_id: string;
  reason: string;
  text: string;
}

export interface TeachRowReason {
  code: string;
  /** Copy nền tảng (explain_copy.py) — không bao giờ là chữ model. */
  text: string;
  values: Record<string, TeachReasonValue>;
}

export interface TeachTestRow {
  /** Số dòng mẫu 1-based người dạy thấy. */
  row: number;
  outcome: TeachRowOutcome;
  cells: TeachCell[];
  reasons: TeachRowReason[];
}

export interface TeachSkillTest {
  result: TeachSkillTestResult;
  test_digest: string;
  rows_before: number;
  rows_after: number;
  truncated: boolean;
  table: { columns: string[]; rows: TeachTestRow[] };
}

export interface TeachExplanationInput {
  letter: string;
  name: string;
  columns: string[];
}

export interface TeachSkillView {
  element_id: string;
  letter: string;
  name: string;
  kind: TeachSkillKind;
  state: TeachSkillState;
  stale_reason?: TeachSkillStaleReason;
  corrections: number;
  explanation: { inputs: TeachExplanationInput[]; rule_text: string; output: string[] };
  test?: TeachSkillTest;
  question?: TeachLessonQuestion;
  element_digest: string;
  open_questions: TeachLessonQuestion[];
}

export interface TeachWiringCheck {
  code: TeachWiringCheckCode;
  ok: boolean;
  letters: string[];
  text: string;
}

export interface TeachWiringProposal {
  proposal_digest: string;
  /** Cạnh [từ, tới] theo chữ cái. */
  edges: [string, string][];
  source: TeachWiringSource;
  confirmed: boolean;
  readback: string;
  checks: TeachWiringCheck[];
}

export type TeachRowKey = Record<string, TeachCell>;

export interface TeachExamResult {
  result: TeachExamVerdict;
  ir_digest: string;
  match_pct: number | null;
  missing: TeachRowKey[];
  extra: TeachRowKey[];
  value_differs: { key: TeachRowKey; col: string; actual: TeachCell; expected: TeachCell }[];
  missing_columns?: string[];
  suspects: string[];
  keys?: string[];
  truncated?: boolean;
  key_error?: string;
  grounding: { value_leaves: number; ungrounded: number };
}

export interface TeachLessonResume {
  updated_at: string;
  updated_by: string | null;
  draft_version: number;
}

export interface TeachPendingRoute {
  turn: number;
  proposed: string;
  candidates: string[];
}

export interface TeachPendingUnlock {
  element_id: string;
  turn: number;
}

/** `TeachSkillLoop` — LoopView: tất cả những gì người dạy (và học trò mô phỏng) thấy. */
export interface TeachLoopView {
  phase: TeachLessonPhase;
  cursor: string | null;
  ir_digest: string;
  draft_version: number;
  skills: TeachSkillView[];
  wiring?: TeachWiringProposal;
  exam?: TeachExamResult;
  resume: TeachLessonResume;
  pending_route: TeachPendingRoute | null;
  pending_unlock: TeachPendingUnlock | null;
}

// ── Lỗi có tên của các cửa bài dạy ──────────────────────────────────────────────────────

/**
 * Mã lỗi đọc từ body problem (`code`, `errors[].code`, `detail.error|code`) theo CẤU TRÚC, không
 * đọc câu chữ. `null` khi body không mang mã.
 */
export function lessonErrorCode(error: unknown): string | null {
  if (!(error instanceof ApiError)) return null;
  try {
    const body = JSON.parse(error.body) as {
      code?: unknown; error?: unknown;
      errors?: { code?: unknown }[];
      detail?: { code?: unknown; error?: unknown } | unknown;
    };
    const detail = body.detail && typeof body.detail === "object" ? (body.detail as Record<string, unknown>) : {};
    const nested = Array.isArray(body.errors) ? body.errors.map((item) => item?.code) : [];
    for (const candidate of [body.code, ...nested, detail.code, detail.error, body.error]) {
      if (typeof candidate === "string" && candidate) return candidate.toUpperCase();
    }
  } catch {
    // body không phải JSON ⇒ không có mã
  }
  return null;
}

/** 409 vì cửa kia đã ghi trước (`DRAFT_VERSION_STALE`) ⇒ nạp lại LoopView rồi để người dạy làm lại. */
export function isLessonStale(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409 && lessonErrorCode(error) === "DRAFT_VERSION_STALE";
}

// ── Client ───────────────────────────────────────────────────────────────────────────────

function lessonPath(sessionId: string, suffix = ""): string {
  return `/teach/${encodeURIComponent(sessionId)}/lesson${suffix}`;
}

function skillPath(sessionId: string, elementId: string, action: string): string {
  return lessonPath(sessionId, `/skills/${encodeURIComponent(elementId)}/${action}`);
}

/**
 * Bóc LoopView: phẳng hoặc trong envelope `{data}`. Hình sai ⇒ ném (fail-loud) — không vẽ một
 * bài dạy rỗng như thể chưa có gì.
 */
export function asLoopView(response: unknown): TeachLoopView {
  const record = (response && typeof response === "object" ? response : {}) as Record<string, unknown>;
  const candidate = (record.data && typeof record.data === "object" ? record.data : record) as Record<string, unknown>;
  if (typeof candidate.phase !== "string" || !Array.isArray(candidate.skills)
      || typeof candidate.draft_version !== "number") {
    throw new Error("phản hồi bài dạy không đúng hình LoopView");
  }
  return candidate as unknown as TeachLoopView;
}

async function post(path: string, body: Record<string, unknown>): Promise<TeachLoopView> {
  return asLoopView(await call(path, { method: "POST", body }));
}

export const teachLessonApi = {
  /**
   * LoopView của phiên (dạy tiếp ở mọi phiên đăng nhập/thiết bị, R-28). Phiên không dạy theo
   * vòng (v1/v2) ⇒ server 404 ⇒ `null`: Portal giữ giao diện cũ.
   */
  async get(sessionId: string): Promise<TeachLoopView | null> {
    try {
      return asLoopView(await call(lessonPath(sessionId)));
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    }
  },

  /** Plan → skills, hoặc sang kỹ năng kế khi kỹ năng ở con trỏ đã khoá. */
  next(sessionId: string, expectVersion: number): Promise<TeachLoopView> {
    return post(lessonPath(sessionId, "/next"), { expect_version: expectVersion });
  },

  /** Chạy kiểm tra RIÊNG một kỹ năng trên dòng mẫu thật (R-18). */
  test(sessionId: string, elementId: string): Promise<TeachLoopView> {
    return post(skillPath(sessionId, elementId, "test"), {});
  },

  /** "Đúng rồi" ⇒ khoá với đúng `test_digest` đang thấy (cũ ⇒ 409 `SKILL_TEST_STALE`). */
  lock(sessionId: string, elementId: string, testDigest: string, expectVersion: number): Promise<TeachLoopView> {
    return post(skillPath(sessionId, elementId, "lock"), { test_digest: testDigest, expect_version: expectVersion });
  },

  /** Mở khoá tường minh — chỉ từ click của người dạy (D-35). */
  unlock(sessionId: string, elementId: string, expectVersion: number): Promise<TeachLoopView> {
    return post(skillPath(sessionId, elementId, "unlock"), { expect_version: expectVersion });
  },

  /** Đề xuất nối dây từ câu của người dạy, hoặc `null` = Tím đề xuất từ cạnh hiện có (D-26). */
  proposeWiring(sessionId: string, text: string | null): Promise<TeachLoopView> {
    return post(lessonPath(sessionId, "/wiring"), { text });
  },

  /** Xác nhận đúng đề xuất đang thấy (`proposal_digest`). */
  confirmWiring(sessionId: string, proposalDigest: string, expectVersion: number): Promise<TeachLoopView> {
    return post(lessonPath(sessionId, "/wiring/confirm"), {
      proposal_digest: proposalDigest, expect_version: expectVersion,
    });
  },

  /**
   * Bài thi cuối (R-23): tải file kết quả mong muốn qua cửa upload có sẵn — KHÔNG gắn vào phiên
   * (nó không phải file mẫu đầu vào) — rồi chạy thi với id upload + cột khoá.
   */
  async exam(sessionId: string, file: File, keys: string[]): Promise<TeachLoopView> {
    const form = new FormData();
    form.set("file", file);
    const uploaded = await api.uploadSample(form);
    const uploadId = uploaded.upload_id;
    if (typeof uploadId !== "string" || !uploadId) throw new Error("phản hồi tải file thiếu upload_id");
    return post(lessonPath(sessionId, "/exam"), { expected_upload_id: uploadId, keys });
  },
};
