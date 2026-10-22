import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FeedbackTab } from "@/components/kb/FeedbackTab";
import { kbFeedbackApi } from "@/lib/kbFeedbackApi";
import type { KbFeedbackRow } from "@/lib/kbFeedbackTypes";

vi.mock("@/lib/kbFeedbackApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFeedbackApi")>();
  return {
    ...actual,
    kbFeedbackApi: { ...actual.kbFeedbackApi, listFeedback: vi.fn(), feedbackSummary: vi.fn() },
  };
});

const REASONS = ["wrong_info", "missing_info", "irrelevant", "hard_to_understand", "other"];

function row(over: Partial<KbFeedbackRow> = {}): KbFeedbackRow {
  return {
    id: "kbm_1", conversation_id: "kbc_1", user_sub: "finance.approver",
    conversation_title: "Nghỉ phép", question: "Nghỉ phép năm được bao nhiêu ngày?",
    standalone_question: null, answer: "Nhân viên được nghỉ 12 ngày phép mỗi năm.",
    citations: [], verdict: "answered", tier: "T1_faq", intent: "policy_question",
    scope_id: 3, feedback: -1, feedback_reason: "missing_info", feedback_note: "thiếu thủ tục",
    created_at: "2026-10-15T16:02:11Z", ...over,
  };
}

function renderTab(rows: KbFeedbackRow[] = [row()]) {
  vi.mocked(kbFeedbackApi.listFeedback).mockResolvedValue({
    feedback: rows, next_cursor: null, has_more: false, reasons: REASONS,
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FeedbackTab />
    </QueryClientProvider>,
  );
}

/** Bộ lọc của lần gọi danh sách gần nhất. */
function lastListFilters() {
  const calls = vi.mocked(kbFeedbackApi.listFeedback).mock.calls;
  return calls[calls.length - 1][0];
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbFeedbackApi.feedbackSummary).mockResolvedValue({
    total: 3, up: 1, down: 2, no_reason: 1,
    by_reason: { wrong_info: 1, missing_info: 0, irrelevant: 0, hard_to_understand: 0, other: 1 },
    reasons: REASONS,
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("R-9 (#5) — màn quản lý đánh giá", () => {
  it("bảng hiện câu hỏi, câu trả lời rút gọn, 👍/👎, lý do, ghi chú, người gửi", async () => {
    renderTab();
    const table = await screen.findByRole("table", { name: /lượt hỏi đã được đánh giá/i });

    expect(within(table).getByText("Nghỉ phép năm được bao nhiêu ngày?")).toBeTruthy();
    expect(within(table).getByText("Nhân viên được nghỉ 12 ngày phép mỗi năm.")).toBeTruthy();
    expect(within(table).getByText("👎")).toBeTruthy();
    expect(within(table).getByText("Thiếu thông tin")).toBeTruthy();
    expect(within(table).getByText("thiếu thủ tục")).toBeTruthy();
    expect(within(table).getByText("finance.approver")).toBeTruthy();
  });

  it("thẻ tổng hợp đọc từ /kb/feedback/summary, đủ 5 lý do kể cả 0", async () => {
    renderTab();
    const cards = await screen.findByRole("region", { name: "Tổng hợp đánh giá" });

    expect(within(cards).getByText("Lượt đã đánh giá")).toBeTruthy();
    expect(within(cards).getByText("Hữu ích 👍")).toBeTruthy();
    expect(within(cards).getByText("Không nêu lý do")).toBeTruthy();
    // Hàng lý do cố định ⇒ không nhảy chỗ khi dữ liệu đổi.
    for (const label of ["Sai thông tin", "Thiếu thông tin", "Không liên quan", "Khó hiểu", "Khác"]) {
      expect(within(cards).getByText(label)).toBeTruthy();
    }
    // Lý do có 0 lượt vẫn hiện (ô "Không liên quan" = 0).
    expect(within(cards).getAllByText("0").length).toBeGreaterThan(0);
  });

  it("lọc giá trị / lý do / khoảng ngày đi vào query của backend", async () => {
    renderTab();
    await screen.findByRole("table", { name: /lượt hỏi đã được đánh giá/i });

    fireEvent.change(screen.getByLabelText("Đánh giá"), { target: { value: "-1" } });
    await waitFor(() => expect(lastListFilters()?.value).toBe(-1));

    fireEvent.change(screen.getByLabelText("Lý do"), { target: { value: "wrong_info" } });
    await waitFor(() => expect(lastListFilters()?.reason).toBe("wrong_info"));

    fireEvent.change(screen.getByLabelText("Từ ngày"), { target: { value: "2026-10-01" } });
    fireEvent.change(screen.getByLabelText("Đến ngày"), { target: { value: "2026-10-15" } });
    await waitFor(() => {
      expect(lastListFilters()?.from).toBe("2026-10-01");
      expect(lastListFilters()?.to).toBe("2026-10-15");
    });

    // Tổng hợp dùng CÙNG bộ lọc ⇒ số đếm không bao giờ nói khác các dòng.
    const sumCalls = vi.mocked(kbFeedbackApi.feedbackSummary).mock.calls;
    expect(sumCalls[sumCalls.length - 1][0]).toMatchObject({
      value: -1, reason: "wrong_info", from: "2026-10-01", to: "2026-10-15",
    });
  });

  it("mở chi tiết xem ĐẦY ĐỦ câu trả lời + trích dẫn", async () => {
    renderTab([row({
      citations: [{
        chunk_id: 812, document_id: 41, doc_code: "QĐ-2026-311", title: "Quy định nghỉ phép",
        section_path: "Điều 5 › Khoản 2", section_label: "Khoản 2", page_from: 3,
        effective_from: "2026-01-01", snippet: "Nhân viên được 12 ngày…",
      }],
    })]);

    fireEvent.click(await screen.findByRole("button", { name: /^Xem chi tiết lượt đánh giá/ }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Câu hỏi của nhân viên")).toBeTruthy();
    expect(within(dialog).getByText("Căn cứ (1)")).toBeTruthy();
    expect(within(dialog).getByText("QĐ-2026-311 · Quy định nghỉ phép")).toBeTruthy();
  });

  it("chưa có lượt nào ⇒ nói rõ, không để màn trống", async () => {
    renderTab([]);

    expect(await screen.findByText("Chưa có lượt nào được đánh giá")).toBeTruthy();
  });
});
