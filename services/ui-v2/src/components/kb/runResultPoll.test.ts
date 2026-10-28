/**
 * Luật nạp lại transcript khi còn lượt chạy chưa kết thúc (access-request-chat-self-service
 * R-12, T-6c) — các hàm thuần của `runResultPoll.ts`.
 */
import { describe, expect, it } from "vitest";
import type { KbMessage, KbRunNextStep } from "@/lib/kbTypes";
import {
  RUN_POLL, TERMINAL_RUN_PHASES, pendingRunIds, runPollInterval, transcriptMessages,
} from "@/components/kb/runResultPoll";

function msg(id: string, step: Partial<KbRunNextStep> | null, role: KbMessage["role"] = "assistant"): KbMessage {
  return {
    id, role, content: id, citations: null, verdict: "answered", tier: "intent", intent: null,
    scope_id: null, scope_label: null, standalone_question: null, clarify_options: null,
    feedback: null, feedback_note: null, created_at: null,
    next_step: step ? { run_id: "run_1", kind: "run_follow", phase: "running", cards: [], ...step } : null,
  };
}

describe("pendingRunIds — lượt chạy nào còn chờ tin kết quả", () => {
  it("tin run_follow chưa kết thúc ⇒ còn chờ", () => {
    expect(pendingRunIds([msg("a", { phase: "awaiting_approval" })])).toEqual(["run_1"]);
  });

  it("tin MỚI NHẤT của lượt đó là run_result ⇒ không chờ nữa", () => {
    expect(pendingRunIds([
      msg("a", { phase: "awaiting_approval" }),
      msg("b", { kind: "run_result", phase: "succeeded" }),
    ])).toEqual([]);
  });

  it("pha cuối (mirror chat_card_schema.TERMINAL_RUN_PHASES) ⇒ không chờ, kể cả kind run_follow", () => {
    for (const phase of TERMINAL_RUN_PHASES) {
      expect(pendingRunIds([msg("a", { phase })])).toEqual([]);
    }
    expect([...TERMINAL_RUN_PHASES].sort())
      .toEqual(["cancelled", "degraded", "failed", "partially_failed", "succeeded"]);
  });

  it("chỉ lượt còn dở được tính; tin KB thường + tin người dùng bị bỏ qua", () => {
    expect(pendingRunIds([
      msg("u", null, "user"),
      msg("kb", null),
      msg("a", { run_id: "run_done", kind: "run_result", phase: "failed" }),
      msg("b", { run_id: "run_wait", phase: "awaiting_login" }),
    ])).toEqual(["run_wait"]);
  });
});

describe("runPollInterval — 10 s, rồi 30 s, thôi sau 30 phút", () => {
  it("nhịp nhanh trong 5 phút đầu", () => {
    expect(runPollInterval(0)).toBe(RUN_POLL.fastMs);
    expect(runPollInterval(RUN_POLL.fastForMs - 1)).toBe(10_000);
  });

  it("nhịp chậm sau đó", () => {
    expect(runPollInterval(RUN_POLL.fastForMs)).toBe(30_000);
  });

  it("quá trần ⇒ false (dừng)", () => {
    expect(runPollInterval(RUN_POLL.maxMs)).toBe(false);
    expect(RUN_POLL.maxMs).toBe(30 * 60_000);
  });
});

describe("transcriptMessages — trang mới nhất ở pages[0]", () => {
  it("đảo thứ tự TRANG, giữ thứ tự trong trang", () => {
    const page = (ids: string[]) => ({
      id: "c", title: "", status: "active", scope: null, created_at: null, updated_at: null,
      messages: ids.map((i) => msg(i, null)), older_cursor: null, has_older: false,
    });
    const data = { pages: [page(["c", "d"]), page(["a", "b"])], pageParams: [null, "x"] };
    expect(transcriptMessages(data).map((m) => m.id)).toEqual(["a", "b", "c", "d"]);
    expect(transcriptMessages(undefined)).toEqual([]);
  });
});
