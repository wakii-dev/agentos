/**
 * teach-compose-v2 T-23 — bài thi cuối (R-23). Đỏ khi gỡ: không gửi cột khoá; nghi ngờ không
 * trỏ về đúng bước; kết quả của IR cũ vẫn hiện như còn hiệu lực.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TeachExamPanel } from "@/components/teach/TeachExamPanel";
import type { TeachExamResult, TeachLoopView } from "@/lib/teachLessonApi";

const EXAM: TeachExamResult = {
  result: "fail", ir_digest: "ir_1", match_pct: 80, missing: [{ "Mã đơn": "D9" }], extra: [],
  value_differs: [{ key: { "Mã đơn": "D2" }, col: "Số tiền", actual: 1000, expected: 1500 }],
  missing_columns: [], suspects: ["D"], keys: ["Mã đơn"], grounding: { value_leaves: 3, ungrounded: 0 },
};

function view(exam?: TeachExamResult, irDigest = "ir_1"): TeachLoopView {
  return {
    phase: "exam", cursor: null, ir_digest: irDigest, draft_version: 6, exam,
    skills: [{
      element_id: "el_D", letter: "D", name: "Tính số tiền", kind: "clean", state: "locked", corrections: 0,
      explanation: { inputs: [], rule_text: "", output: [] }, element_digest: "d", open_questions: [],
    }],
    resume: { updated_at: "2026-10-23T08:00:00Z", updated_by: null, draft_version: 6 },
    pending_route: null, pending_unlock: null,
  };
}

describe("TeachExamPanel", () => {
  it("tải file + cột khoá ⇒ chạy thi", async () => {
    const onRun = vi.fn();
    render(<TeachExamPanel view={view()} busy={false} onRun={onRun} onReview={vi.fn()} />);
    const file = new File(["Mã đơn,Số tiền\nD1,1"], "ket-qua.csv", { type: "text/csv" });
    await userEvent.upload(screen.getByLabelText("File kết quả mong muốn"), file);
    await userEvent.type(screen.getByLabelText(/Cột xác định một dòng/), "Mã đơn");
    await userEvent.click(screen.getByRole("button", { name: "Chạy bài thi" }));
    expect(onRun).toHaveBeenCalledWith(file, ["Mã đơn"]);
  });

  it("trượt ⇒ lệch cụ thể + “Xem lại D” mở đúng thẻ (không tự mở khoá)", async () => {
    const onReview = vi.fn();
    render(<TeachExamPanel view={view(EXAM)} busy={false} onRun={vi.fn()} onReview={onReview} />);
    expect(screen.getByTestId("exam-result").getAttribute("data-exam-result")).toBe("fail");
    expect(screen.getByText(/Số tiền: ra “1.000”, mong muốn “1.500”/)).toBeTruthy();
    expect(screen.getByText(/Thiếu 1 dòng: Mã đơn = D9/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Xem lại D · Tính số tiền" }));
    expect(onReview).toHaveBeenCalledWith("el_D");
  });

  it("IR đã đổi sau lần thi ⇒ nói phải thi lại", () => {
    render(<TeachExamPanel view={view({ ...EXAM, result: "pass", match_pct: 100 }, "ir_2")} busy={false} onRun={vi.fn()} onReview={vi.fn()} />);
    expect(screen.getByTestId("exam-result").getAttribute("data-exam-current")).toBe("false");
    expect(screen.getByText(/cần thi lại/)).toBeTruthy();
  });
});
