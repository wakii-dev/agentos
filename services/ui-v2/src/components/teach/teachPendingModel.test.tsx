/**
 * teach-compose-v2 T-11 (R-5 · R-6 · R-9; hình node D-6 · D-7; hợp đồng D-20).
 *
 * Fixture dựng theo D-6: `current_graph.nodes` có node `{kind/status: "pending", reason,
 * question, ir_element, evidence, expected_kind}` (không thẻ kỹ năng, không thao tác) và node
 * thật mang `rows_before/rows_after/dry_run_status`. Mỗi test đỏ khi gỡ phần tương ứng:
 * chèn node chờ (`withComposeV2`), cổng kích hoạt (`pendingNodes` trong `activationReadiness`),
 * câu hỏi gắn phần tử (`elementQuestions`), chạy khô (`dryRunView`).
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  activationReadiness, draftSteps, draftUnderstanding, openRuleQuestions, trialView,
} from "@/components/teach/teachDraftModel";
import { PENDING_REASON_COPY, PENDING_REASON_FALLBACK, pendingReasonLabel } from "@/components/teach/teachPendingModel";
import { t } from "@/lib/i18n";
import { TeachStepActions } from "@/components/teach/TeachStepActions";
import { TeachStepsStep } from "@/components/teach/TeachStepsStep";
import { initialTeachState } from "@/components/teach/teachReducer";
import type { TeachDraft, TeachGraphNode, TeachTrialVerdict } from "@/lib/teachApi";

const PASS: TeachTrialVerdict = { overall_status: "pass", results: [] };

const PENDING_NODE: TeachGraphNode = {
  id: "stp_filter",
  kind: "pending",
  status: "pending",
  reason: "rule_not_expressible",
  question: { id: "q_1", text: "Bỏ dòng nào khi cột Trạng thái là gì?" },
  ir_element: "stp_filter",
  evidence: [{ turn: 1, quote: "bỏ các dòng đã huỷ" }],
  expected_kind: "clean",
};

function v2Draft(nodes: TeachGraphNode[], extra: Partial<TeachDraft> = {}): TeachDraft {
  return {
    session_id: "ts_v2",
    team_proposal: {
      skills: [
        { id: "src_bank", name: "Nhận sổ phụ", skill_type: "upload" },
        { id: "out_report", name: "Lập báo cáo", skill_type: "report" },
      ],
      rule_questions: [],
    },
    current_graph: { nodes },
    ...extra,
  };
}

const REAL_SRC: TeachGraphNode = { id: "src_bank", rows_before: 12, rows_after: 12, dry_run_status: "pass" };
const REAL_OUT: TeachGraphNode = { id: "out_report" };

/** `ProcessIrPendingReason` của hợp đồng, đọc từ client TS sinh ra (khuôn `labels.test.ts`). */
function contractPendingReasons(): string[] {
  const generated = join(process.cwd(), "..", "..", "contracts/generated/ts/schemas.ts");
  const union = /export type ProcessIrPendingReason =([\s\S]*?);/.exec(readFileSync(generated, "utf8"))?.[1];
  if (!union) throw new Error("không tìm thấy ProcessIrPendingReason trong client sinh ra");
  const values = [...union.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]!);
  expect(values.length).toBeGreaterThan(4);
  return values;
}

describe("lý do chờ ↔ vốn từ hợp đồng (D-6)", () => {
  it("mỗi lý do của hợp đồng có đúng một câu tiếng Việt, không thừa không thiếu", () => {
    expect(Object.keys(PENDING_REASON_COPY).sort()).toEqual(contractPendingReasons().sort());
  });

  it("nguồn chưa gắn file mẫu có câu riêng, không rơi về câu chung", () => {
    expect(pendingReasonLabel("sample_unbound")).toContain("file mẫu");
    expect(pendingReasonLabel("sample_unbound")).not.toBe(t(PENDING_REASON_FALLBACK));
  });

  it("lý do lạ ⇒ câu chung, không lộ chuỗi máy", () => {
    expect(pendingReasonLabel("brand_new_reason")).toBe(t(PENDING_REASON_FALLBACK));
    expect(pendingReasonLabel(undefined)).toBe(t(PENDING_REASON_FALLBACK));
  });
});

describe("node chờ trong các bước (R-5)", () => {
  it("node chờ hiện đúng chỗ trong luồng, có lý do + câu hỏi + bằng chứng", () => {
    const steps = draftSteps(v2Draft([REAL_SRC, PENDING_NODE, REAL_OUT]));
    expect(steps.map((step) => step.id)).toEqual(["src_bank", "stp_filter", "out_report"]);
    const pending = steps[1]!;
    expect(pending.pending).toEqual({
      reason: "rule_not_expressible",
      reasonLabel: PENDING_REASON_COPY.rule_not_expressible,
      quote: "bỏ các dòng đã huỷ",
    });
    expect(pending.kindLabel).toBe("Xử lý dữ liệu");
    expect(pending.questions).toEqual(["Bỏ dòng nào khi cột Trạng thái là gì?"]);
    expect(steps[0]!.pending).toBeUndefined();
  });

  it("node chờ đứng đầu sơ đồ ⇒ đứng đầu danh sách", () => {
    expect(draftSteps(v2Draft([PENDING_NODE, REAL_SRC, REAL_OUT])).map((step) => step.id))
      .toEqual(["stp_filter", "src_bank", "out_report"]);
  });

  it("bản nháp chỉ có sơ đồ (chưa có thẻ) vẫn hiện node chờ, một lần", () => {
    const steps = draftSteps({ session_id: "s", current_graph: { nodes: [REAL_SRC, PENDING_NODE] } });
    expect(steps.map((step) => [step.id, Boolean(step.pending)])).toEqual([["src_bank", false], ["stp_filter", true]]);
  });

  it("phiên v1 (không node chờ, không chạy khô) ⇒ bước y như cũ", () => {
    const steps = draftSteps(v2Draft([{ id: "src_bank" }, REAL_OUT]));
    expect(steps.every((step) => !step.pending && !step.dryRun && !step.questions)).toBe(true);
  });
});

describe("cổng kích hoạt (D-6: node chờ luôn là câu hỏi mở)", () => {
  it("còn node chờ ⇒ khoá kích hoạt kể cả khi chạy thử đạt và không có rule_questions", () => {
    const draft = v2Draft([REAL_SRC, PENDING_NODE, REAL_OUT]);
    expect(openRuleQuestions(draft).map((item) => item.element_id)).toEqual(["stp_filter"]);
    expect(activationReadiness({ draft, trial: PASS, trialStale: false })).toEqual({
      ready: false,
      reason: "Còn 1 bước đang chờ bạn trả lời — trả lời câu hỏi trong hội thoại rồi mới kích hoạt được.",
    });
  });

  it("node chờ + câu hỏi cùng element_id ⇒ đếm một lần", () => {
    const draft = v2Draft([REAL_SRC, PENDING_NODE, REAL_OUT]);
    draft.team_proposal!.rule_questions = [{ question: "Bỏ dòng nào?", element_id: "stp_filter", reason: "rule_not_expressible" }];
    expect(openRuleQuestions(draft)).toHaveLength(1);
  });

  it("trả lời xong ⇒ node thành node thật, cùng id, cạnh không đổi ⇒ mở khoá", () => {
    const answered = v2Draft([REAL_SRC, { id: "stp_filter", rows_before: 12, rows_after: 9, dry_run_status: "pass" }, REAL_OUT]);
    answered.team_proposal!.skills!.splice(1, 0, { id: "stp_filter", name: "Lọc dòng đã huỷ", skill_type: "transform" });
    expect(openRuleQuestions(answered)).toEqual([]);
    expect(activationReadiness({ draft: answered, trial: PASS, trialStale: false })).toEqual({ ready: true, reason: "" });
    expect(draftSteps(answered)[1]!.dryRun?.label).toBe("Chạy trên file mẫu: 12 → 9 dòng.");
  });
});

describe("chạy khô trên file mẫu (R-6, D-7)", () => {
  it("số dòng trước/sau hiện trên bước", () => {
    expect(draftSteps(v2Draft([REAL_SRC, REAL_OUT]))[0]!.dryRun).toEqual({ status: "pass", label: "Chạy trên file mẫu: 12 → 12 dòng." });
  });

  it("unverified_no_rows ⇒ nói 'chưa kiểm được', không giả đạt", () => {
    const view = draftSteps(v2Draft([{ id: "src_bank", dry_run_status: "unverified_no_rows" }, REAL_OUT]))[0]!.dryRun;
    expect(view?.status).toBe("no_rows");
    expect(view?.label).toContain("Chưa kiểm được");
  });

  it("skipped_upstream_pending ⇒ nói bước trước còn chờ, không 'chưa đọc được'", () => {
    const view = draftSteps(v2Draft([{ id: "src_bank", dry_run_status: "skipped_upstream_pending" }, REAL_OUT]))[0]!.dryRun;
    expect(view?.status).toBe("skipped");
    expect(view?.label).toContain("bước phía trước còn chờ");
  });

  it("có trạng thái mà thiếu số dòng ⇒ 'chưa đọc được', không im lặng", () => {
    expect(draftSteps(v2Draft([{ id: "src_bank", dry_run_status: "pass" }, REAL_OUT]))[0]!.dryRun?.status).toBe("unknown");
  });
});

describe("câu hỏi gắn phần tử (R-9)", () => {
  it("câu có element_id của một bước hiện trên bước đó, không lặp ở 'Còn thiếu thông tin'", () => {
    const draft = v2Draft([REAL_SRC, REAL_OUT]);
    draft.team_proposal!.rule_questions = [
      { question: "Cột số tiền là cột nào?", element_id: "src_bank" },
      { question: "Gửi cho ai?" },
    ];
    expect(draftSteps(draft)[0]!.questions).toEqual(["Cột số tiền là cột nào?"]);
    expect(draftUnderstanding(draft).openQuestions).toEqual(["Gửi cho ai?"]);
  });

  it("element_id không có trong sơ đồ ⇒ vẫn hiện ở 'Còn thiếu thông tin' (không giấu)", () => {
    const draft = v2Draft([REAL_SRC, REAL_OUT]);
    draft.team_proposal!.rule_questions = [{ question: "Kỳ nào?", element_id: "prm_missing" }];
    expect(draftUnderstanding(draft).openQuestions).toEqual(["Kỳ nào?"]);
  });
});

describe("chạy thử: bước sau bước chờ (D-6 upstream_pending)", () => {
  it("cờ upstream_pending được giữ trên dòng kết quả", () => {
    const view = trialView({ overall_status: "pass", results: [{ skill_id: "out_report", skill_name: "Lập báo cáo", status: "pass", upstream_pending: true }] });
    expect(view?.rows[0]?.upstreamPending).toBe(true);
  });
});

// Bài dạy từng bước có test riêng và gọi API; ở đây chỉ cần bước ② + thanh dưới.
vi.mock("@/components/teach/TeachLessonPanel", () => ({ TeachLessonPanel: () => null }));

describe("TeachStepsStep + thanh dưới — bước chờ (R-5, INV-2)", () => {
  it("hiện bước chờ + câu hỏi; nút trả lời đưa con trỏ về ô hội thoại; không có ô sửa thao tác", async () => {
    render(<>
      <textarea id="teach-message" aria-label="Mô tả việc cần làm" />
      <TeachStepsStep
        state={{ ...initialTeachState, draft: v2Draft([REAL_SRC, PENDING_NODE, REAL_OUT]), trial: PASS }}
        dispatch={vi.fn()} onSay={vi.fn()} deviceActions={{} as never} onOpenForm={vi.fn()} sessionId={null}
      />
      <TeachStepActions
        step="steps" draft={v2Draft([REAL_SRC, PENDING_NODE, REAL_OUT])} trial={PASS} trialStale={false}
        trialRunning={false} activating={false} form={initialTeachState.form}
        onGo={vi.fn()} onRunTrial={vi.fn()} onActivate={vi.fn()}
      />
    </>);
    expect(screen.getByText("3 bước")).toBeTruthy();
    const step = screen.getByTestId("pending-step");
    expect(step.getAttribute("data-pending-reason")).toBe("rule_not_expressible");
    expect(step.textContent).toContain("Đang chờ bạn trả lời");
    expect(step.textContent).toContain(PENDING_REASON_COPY.rule_not_expressible);
    expect(step.textContent).toContain("Bỏ dòng nào khi cột Trạng thái là gì?");
    expect(within(step).queryAllByRole("textbox")).toHaveLength(0);
    expect(within(step).queryAllByRole("combobox")).toHaveLength(0);
    await userEvent.click(within(step).getByRole("button", { name: "Trả lời trong hội thoại" }));
    expect(document.activeElement?.id).toBe("teach-message");
    expect(screen.getByTestId("teach-readiness-reason").textContent).toContain("1 bước đang chờ");
    expect(screen.getAllByTestId("step-dry-run")[0]!.textContent).toBe("Chạy trên file mẫu: 12 → 12 dòng.");
  });
});
