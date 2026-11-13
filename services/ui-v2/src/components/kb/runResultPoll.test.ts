/**
 * Luật nạp lại transcript khi còn lượt chạy chưa kết thúc (access-request-chat-self-service
 * R-12, T-6c) — các hàm thuần của `runResultPoll.ts`.
 */
import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { KbMessage, KbRunNextStep } from "@/lib/kbTypes";
import {
  RUN_POLL, TERMINAL_RUN_PHASES, awaitingRecapRunIds, pendingRunIds, runPollInterval,
  transcriptMessages, useRunResultPoll, withRecapPoll,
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

describe("pendingRunIds — chuỗi chuyển giao (spec chat-inline-approval R-1)", () => {
  const chain = ["run_p", "run_c"];

  it("tin mang chuỗi còn dở ⇒ chỉ một lượt hiệu lực, không kể cả lượt cha", () => {
    expect(pendingRunIds([
      msg("a", { run_id: "run_p", phase: "running" }),
      msg("b", { run_id: "run_c", phase: "awaiting_approval", chain_run_ids: chain }),
    ])).toEqual(["run_c"]);
  });

  it("kết quả của lượt con khép cả tin cũ của lượt cha", () => {
    expect(pendingRunIds([
      msg("a", { run_id: "run_p", phase: "awaiting_approval" }),
      msg("b", { run_id: "run_c", kind: "run_result", phase: "succeeded", chain_run_ids: chain }),
    ])).toEqual([]);
  });

  it("hai tin cùng lượt hiệu lực ⇒ một id, theo tin mới nhất", () => {
    const pending = { run_id: "run_c", chain_run_ids: chain };
    expect(pendingRunIds([
      msg("a", { ...pending, phase: "running" }),
      msg("b", { ...pending, phase: "awaiting_approval" }),
    ])).toEqual(["run_c"]);
    expect(pendingRunIds([
      msg("a", { ...pending, phase: "awaiting_approval" }),
      msg("b", { ...pending, kind: "run_result", phase: "failed" }),
    ])).toEqual([]);
  });

  it("tin sau chỉ nêu đoạn cuối chuỗi ⇒ tin cũ còn đứng tên lượt đầu không giữ nhịp nạp", () => {
    expect(pendingRunIds([
      msg("a", { run_id: "run_c", phase: "awaiting_approval", chain_run_ids: chain }),
      msg("b", { run_id: "run_d", kind: "run_result", phase: "succeeded",
        chain_run_ids: ["run_c", "run_d"] }),
    ])).toEqual([]);
  });

  it("chuỗi không nêu chính lượt hiệu lực ⇒ vẫn theo lượt đó", () => {
    expect(pendingRunIds([
      msg("a", { run_id: "run_c", phase: "running", chain_run_ids: ["run_p"] }),
    ])).toEqual(["run_c"]);
  });

  it("lượt độc lập trong cùng hội thoại vẫn được theo", () => {
    expect(pendingRunIds([
      msg("a", { run_id: "run_c", kind: "run_result", phase: "failed", chain_run_ids: chain }),
      msg("b", { run_id: "run_x", phase: "running" }),
    ])).toEqual(["run_x"]);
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

describe("awaitingRecapRunIds — chờ tin tóm tắt tự động (spec kb-chat-run-recap R-7)", () => {
  const AT = "2026-11-10T10:00:00Z";
  const T0 = Date.parse(AT);
  const at = (m: KbMessage, created_at: string | null = AT): KbMessage => ({ ...m, created_at });
  const result = (step: Partial<KbRunNextStep> = {}) =>
    at(msg("r", { kind: "run_result", phase: "succeeded", recap_expected: true, ...step }));
  const recap = (runId = "run_1") =>
    at(msg("s", { run_id: runId, kind: "run_recap", phase: "succeeded" }));

  it("run_result báo recap_expected, chưa có tóm tắt, mới ghi ⇒ chờ", () => {
    expect(awaitingRecapRunIds([result()], T0 + 1_000)).toEqual(["run_1"]);
  });

  it("không có recap_expected (vắng / false) ⇒ không chờ", () => {
    expect(awaitingRecapRunIds([result({ recap_expected: undefined })], T0)).toEqual([]);
    expect(awaitingRecapRunIds([result({ recap_expected: false })], T0)).toEqual([]);
  });

  it("tin run_recap của đúng lượt đó về ⇒ thôi chờ; tóm tắt của lượt khác không khép", () => {
    expect(awaitingRecapRunIds([result(), recap()], T0 + 1_000)).toEqual([]);
    expect(awaitingRecapRunIds([result(), recap("run_x")], T0 + 1_000)).toEqual(["run_1"]);
  });

  it("quá recapWaitMs (2 phút) kể từ created_at của tin kết quả ⇒ thôi chờ", () => {
    expect(RUN_POLL.recapWaitMs).toBe(120_000);
    expect(awaitingRecapRunIds([result()], T0 + RUN_POLL.recapWaitMs - 1)).toEqual(["run_1"]);
    expect(awaitingRecapRunIds([result()], T0 + RUN_POLL.recapWaitMs)).toEqual([]);
  });

  it("created_at null hoặc không đọc được ⇒ không chờ", () => {
    expect(awaitingRecapRunIds([at(result(), null)], T0)).toEqual([]);
    expect(awaitingRecapRunIds([at(result(), "không-phải-ngày")], T0)).toEqual([]);
  });

  it("tin mới nhất của lượt là run_follow (chạy lại) ⇒ tin kết quả cũ không giữ nhịp chờ tóm tắt", () => {
    expect(awaitingRecapRunIds([result(), at(msg("f", { phase: "running" }))], T0)).toEqual([]);
  });

  it("tin run_recap không bao giờ là lượt đang chờ (pendingRunIds)", () => {
    expect(pendingRunIds([recap()])).toEqual([]);
    expect(pendingRunIds([result(), recap()])).toEqual([]);
    expect(pendingRunIds([at(msg("s", { kind: "run_recap", phase: "running" }))])).toEqual([]);
  });
});

describe("withRecapPoll — nhịp khi còn chờ tóm tắt", () => {
  it("không chờ tóm tắt ⇒ giữ nguyên nhịp của lượt đang chờ (kể cả false = thôi)", () => {
    expect(withRecapPoll(false, false)).toBe(false);
    expect(withRecapPoll(RUN_POLL.slowMs, false)).toBe(RUN_POLL.slowMs);
  });

  it("chờ tóm tắt ⇒ nạp mỗi recapMs (4 s), lấy nhịp nhanh hơn khi có cả lượt đang chờ", () => {
    expect(RUN_POLL.recapMs).toBe(4_000);
    expect(withRecapPoll(false, true)).toBe(4_000);
    expect(withRecapPoll(RUN_POLL.fastMs, true)).toBe(4_000);
    expect(withRecapPoll(2_000, true)).toBe(2_000);
  });
});

describe("useRunResultPoll — tin kết quả báo sẽ có tóm tắt", () => {
  afterEach(() => { vi.useRealTimers(); });
  const AT = "2026-11-10T10:00:00Z";
  const pages = (...messages: KbMessage[]) => ({ state: { data: { pageParams: [null], pages: [{
    id: "c", title: "", status: "active", scope: null, created_at: null, updated_at: null,
    messages, older_cursor: null, has_older: false,
  }] } } });
  const result = { ...msg("r", { kind: "run_result", phase: "succeeded", recap_expected: true }),
    created_at: AT };

  it("nạp mỗi 4 s khi chờ tóm tắt; tóm tắt về hoặc quá 2 phút ⇒ thôi", () => {
    vi.useFakeTimers();
    vi.setSystemTime(Date.parse(AT) + 1_000);
    const { result: hook } = renderHook(() => useRunResultPoll("c"));
    expect(hook.current(pages(result))).toBe(RUN_POLL.recapMs);
    const recap = { ...msg("s", { kind: "run_recap", phase: "succeeded" }), created_at: AT };
    expect(hook.current(pages(result, recap))).toBe(false);
    vi.setSystemTime(Date.parse(AT) + RUN_POLL.recapWaitMs);
    expect(hook.current(pages(result))).toBe(false);
  });

  it("không có hội thoại ⇒ không nạp", () => {
    vi.useFakeTimers();
    vi.setSystemTime(Date.parse(AT));
    const { result: hook } = renderHook(() => useRunResultPoll(undefined));
    expect(hook.current(pages(result))).toBe(false);
  });
});
