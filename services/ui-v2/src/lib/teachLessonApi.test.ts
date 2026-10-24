/**
 * teach-compose-v2 T-23 — client bài dạy ↔ hợp đồng (D-29, rules §8.5).
 *
 * `teachLessonApi.ts` là bản sao tay của `teach-skill-loop.schema.json` (ui-v2 không import
 * client sinh ra). Test đọc client TS SINH RA (`make contracts-gen`) và so từng vốn từ + tên
 * trường: đổi hợp đồng mà quên bản sao ⇒ đỏ. Các test cửa khẳng định đường + thân request
 * (expect_version, test_digest) và luật 404 ⇒ "không phải bài dạy", 409 stale ⇒ nạp lại.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/http";

const callMock = vi.fn();
const uploadMock = vi.fn();
vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: (...args: unknown[]) => callMock(...args) };
});
vi.mock("@/lib/api", () => ({ api: { uploadSample: (form: FormData) => uploadMock(form) } }));

const {
  asLoopView, EXAM_VERDICTS, isLessonStale, LESSON_PHASES, lessonErrorCode, ROW_OUTCOMES, SKILL_KINDS,
  SKILL_STATES, STALE_REASONS, teachLessonApi, TEST_RESULTS, WIRING_CHECK_CODES, WIRING_SOURCES,
} = await import("@/lib/teachLessonApi");

const GENERATED = readFileSync(join(process.cwd(), "..", "..", "contracts/generated/ts/schemas.ts"), "utf8");

function union(name: string): string[] {
  const body = new RegExp(`export type ${name} =([\\s\\S]*?);`).exec(GENERATED)?.[1];
  if (!body) throw new Error(`không thấy ${name} trong client sinh ra`);
  return [...body.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]!).sort();
}

function fields(name: string): string[] {
  const body = new RegExp(`export interface ${name} \\{([\\s\\S]*?)\\n\\}`).exec(GENERATED)?.[1];
  if (!body) throw new Error(`không thấy ${name} trong client sinh ra`);
  return [...body.matchAll(/^ {2}(\w+)\??:/gm)].map((m) => m[1]!).sort();
}

const VIEW = {
  phase: "skills", cursor: "stp_a", ir_digest: "d0", draft_version: 7, skills: [],
  resume: { updated_at: "2026-10-23T08:00:00Z", updated_by: "u", draft_version: 7 },
  pending_route: null, pending_unlock: null,
};

describe("vốn từ ↔ hợp đồng sinh ra", () => {
  it.each([
    ["TeachSkillLoopPhase", LESSON_PHASES], ["TeachSkillLoopSkillKind", SKILL_KINDS],
    ["ProcessIrSkillState", SKILL_STATES], ["ProcessIrSkillStaleReason", STALE_REASONS],
    ["TeachSkillLoopTestResult", TEST_RESULTS], ["TeachSkillLoopRowOutcome", ROW_OUTCOMES],
    ["TeachSkillLoopWiringSource", WIRING_SOURCES], ["TeachSkillLoopWiringCheckCode", WIRING_CHECK_CODES],
    ["TeachSkillLoopExamVerdict", EXAM_VERDICTS],
  ])("%s khớp đúng", (name, values) => {
    expect([...values].sort()).toEqual(union(name));
  });

  it.each([
    ["TeachSkillLoop", ["cursor", "draft_version", "exam", "ir_digest", "pending_route", "pending_unlock", "phase", "resume", "skills", "wiring"]],
    ["TeachSkillLoopSkillView", ["corrections", "element_digest", "element_id", "explanation", "kind", "letter", "name", "open_questions", "question", "stale_reason", "state", "test"]],
    ["TeachSkillLoopSkillTest", ["result", "rows_after", "rows_before", "table", "test_digest", "truncated"]],
    ["TeachSkillLoopTestRow", ["cells", "outcome", "reasons", "row"]],
    ["TeachSkillLoopRowReason", ["code", "text", "values"]],
    ["TeachSkillLoopWiringProposal", ["checks", "confirmed", "edges", "proposal_digest", "readback", "source"]],
    ["TeachSkillLoopWiringCheck", ["code", "letters", "ok", "text"]],
    ["TeachSkillLoopExamResult", ["extra", "grounding", "ir_digest", "key_error", "keys", "match_pct", "missing", "missing_columns", "result", "suspects", "truncated", "value_differs"]],
    ["TeachSkillLoopPendingRoute", ["candidates", "proposed", "turn"]],
    ["TeachSkillLoopPendingUnlock", ["element_id", "turn"]],
    ["TeachSkillLoopResume", ["draft_version", "updated_at", "updated_by"]],
  ])("trường của %s = trường bản sao tay dùng", (name, expected) => {
    expect(fields(name)).toEqual([...expected].sort());
  });
});

describe("cửa bài dạy", () => {
  beforeEach(() => {
    callMock.mockReset();
    uploadMock.mockReset();
  });

  it("GET lesson trả LoopView (phẳng hoặc trong envelope)", async () => {
    callMock.mockResolvedValueOnce({ ok: true, data: VIEW });
    await expect(teachLessonApi.get("ts_1")).resolves.toMatchObject({ cursor: "stp_a", draft_version: 7 });
    expect(callMock).toHaveBeenCalledWith("/teach/ts_1/lesson");
  });

  it("phiên không dạy theo vòng ⇒ 404 ⇒ null; lỗi khác ném ra", async () => {
    callMock.mockRejectedValueOnce(new ApiError(404, "Not Found", ""));
    await expect(teachLessonApi.get("ts_1")).resolves.toBeNull();
    callMock.mockRejectedValueOnce(new ApiError(500, "Server Error", ""));
    await expect(teachLessonApi.get("ts_1")).rejects.toBeInstanceOf(ApiError);
  });

  it("hình sai ⇒ ném (không vẽ bài dạy rỗng)", () => {
    expect(() => asLoopView({ ok: true, data: { phase: "skills" } })).toThrow();
  });

  it("khoá gửi đúng test_digest + expect_version tới đường của đúng kỹ năng", async () => {
    callMock.mockResolvedValueOnce(VIEW);
    await teachLessonApi.lock("ts_1", "stp/a", "td_9", 7);
    expect(callMock).toHaveBeenCalledWith("/teach/ts_1/lesson/skills/stp%2Fa/lock", {
      method: "POST", body: { test_digest: "td_9", expect_version: 7 },
    });
  });

  it("xác nhận nối dây gửi proposal_digest + expect_version", async () => {
    callMock.mockResolvedValueOnce(VIEW);
    await teachLessonApi.confirmWiring("ts_1", "pd_1", 7);
    expect(callMock).toHaveBeenCalledWith("/teach/ts_1/lesson/wiring/confirm", {
      method: "POST", body: { proposal_digest: "pd_1", expect_version: 7 },
    });
  });

  it("bài thi tải file KHÔNG gắn vào phiên rồi gửi id upload + cột khoá", async () => {
    uploadMock.mockResolvedValueOnce({ upload_id: "up_1" });
    callMock.mockResolvedValueOnce(VIEW);
    await teachLessonApi.exam("ts_1", new File(["a"], "ket-qua.csv"), ["Mã đơn"]);
    const form = uploadMock.mock.calls[0]![0] as FormData;
    expect(form.get("session_id")).toBeNull();
    expect(callMock).toHaveBeenCalledWith("/teach/ts_1/lesson/exam", {
      method: "POST", body: { expected_upload_id: "up_1", keys: ["Mã đơn"] },
    });
  });

  it("409 DRAFT_VERSION_STALE nhận theo mã, không theo câu chữ", () => {
    const stale = new ApiError(409, "Conflict", JSON.stringify({ errors: [{ code: "DRAFT_VERSION_STALE" }] }));
    const locked = new ApiError(409, "Conflict", JSON.stringify({ detail: { error: "SKILL_LOCKED" } }));
    expect(isLessonStale(stale)).toBe(true);
    expect(isLessonStale(locked)).toBe(false);
    expect(lessonErrorCode(locked)).toBe("SKILL_LOCKED");
    expect(lessonErrorCode(new Error("x"))).toBeNull();
  });
});
