/**
 * Hợp đồng URL / method / body của `kbLearningApi` với `routes_kb_unanswered.py`,
 * `routes_kb_regression.py`, `routes_kb_conflict_reconcile.py`, `routes_kb_quality.py` —
 * mock ở biên `lib/http.call`: đổi tên đường dẫn ở một phía là đỏ.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { call } from "@/lib/http";
import { kbLearningApi } from "@/lib/kbLearningApi";

vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: vi.fn().mockResolvedValue({}) };
});

const last = () => vi.mocked(call).mock.calls.at(-1) as [string, { method?: string; body?: unknown }?];

beforeEach(() => vi.mocked(call).mockClear());

describe("kbLearningApi", () => {
  it("nhóm + chẩn đoán", async () => {
    await kbLearningApi.unansweredGroups(30);
    expect(last()[0]).toBe("/kb/unanswered/groups?days=30");
    await kbLearningApi.unansweredDiagnosis(42);
    expect(last()[0]).toBe("/kb/unanswered/42/diagnosis");
  });

  it("đánh dấu ca: văn bản chỉ đi kèm 'trả lời từ văn bản'", async () => {
    await kbLearningApi.markCase(7, { expected_kind: "answer_from_document", expected_document_id: 12 });
    expect(last()).toEqual(["/kb/regression/cases", {
      method: "POST", body: { unanswered_id: 7, expected_kind: "answer_from_document", expected_document_id: 12 },
    }]);
    await kbLearningApi.markCase(7, { expected_kind: "ask_back", expected_document_id: 12 });
    expect(last()[1]?.body).toEqual({ unanswered_id: 7, expected_kind: "ask_back", expected_document_id: null });
  });

  it("ca: list / patch / retire", async () => {
    await kbLearningApi.listCases("retired", "abc");
    expect(last()[0]).toBe("/kb/regression/cases?status=retired&cursor=abc");
    await kbLearningApi.updateCase(5, { expected_kind: "refuse_correctly" });
    expect(last()).toEqual(["/kb/regression/cases/5", {
      method: "PATCH", body: { expected_kind: "refuse_correctly", expected_document_id: null },
    }]);
    await kbLearningApi.retireCase(5);
    expect(last()).toEqual(["/kb/regression/cases/5", { method: "DELETE" }]);
  });

  it("lần chạy", async () => {
    await kbLearningApi.listRuns();
    expect(last()[0]).toBe("/kb/regression/runs?limit=20");
    await kbLearningApi.runReport(3);
    expect(last()[0]).toBe("/kb/regression/runs/3");
    await kbLearningApi.runNow();
    expect(last()).toEqual(["/kb/regression/runs", { method: "POST" }]);
  });

  it("xét lại cờ", async () => {
    await kbLearningApi.latestReconcile();
    expect(last()[0]).toBe("/kb/conflicts/reconcile");
    await kbLearningApi.planReconcile();
    expect(last()).toEqual(["/kb/conflicts/reconcile/plan", { method: "POST" }]);
    await kbLearningApi.applyReconcile(11);
    expect(last()).toEqual(["/kb/conflicts/reconcile/11/apply", { method: "POST" }]);
  });

  it("sức khoẻ: refresh chỉ gửi khi bấm kiểm tra lại", async () => {
    await kbLearningApi.health();
    expect(last()[0]).toBe("/kb/quality/health");
    await kbLearningApi.health(true);
    expect(last()[0]).toBe("/kb/quality/health?refresh=true");
  });
});
