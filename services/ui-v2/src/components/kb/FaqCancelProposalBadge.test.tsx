/**
 * #2769 (góp ý HR 4.5) — cổng chặn một FAQ AI sinh thì chỉ ĐỀ XUẤT huỷ: hàng ở Mở mang
 * nhãn "Đề xuất huỷ" + lý do của cổng; bộ lọc "Đề xuất huỷ" chỉ giữ các hàng đó.
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { FaqCancelProposalBadge, cancelProposalText } from "@/components/kb/FaqCancelProposalBadge";
import { matchesViewFilters } from "@/lib/kbFaqFilters";
import type { KbFaq } from "@/lib/kbFaqTypes";

const ROW = {
  id: 9, status: "candidate", review_state: "open", needs_review: true,
  cancel_proposal: { kind: "proposed", reason: "answer_not_verbatim", detail: "đoạn trích không có trong mục nguồn" },
} as unknown as KbFaq;

describe("#2769 — Đề xuất huỷ", () => {
  it("hiện nhãn + lý do của cổng (mã đã dịch, câu của server)", () => {
    render(<FaqCancelProposalBadge row={ROW} />);
    expect(screen.getByText("Đề xuất huỷ")).toBeTruthy();
    const text = screen.getByTestId("faq-cancel-proposal").textContent ?? "";
    expect(text).toContain("Đáp án không phải trích nguyên văn");
    expect(text).toContain("đoạn trích không có trong mục nguồn");
    expect(text).toContain("Chưa dùng để trả lời");
  });

  it("không có đề xuất ⇒ không có nhãn, không có câu", () => {
    const plain = { ...ROW, cancel_proposal: null } as KbFaq;
    const { container } = render(<FaqCancelProposalBadge row={plain} />);
    expect(container.textContent).toBe("");
    expect(cancelProposalText(plain)).toBe("");
  });

  it("bộ lọc “Đề xuất huỷ” chỉ giữ hàng có đề xuất; hàng đề xuất vẫn là “Còn hoạt động”", () => {
    const plain = { ...ROW, id: 10, cancel_proposal: null } as KbFaq;
    const none = new Set<number>();
    expect(matchesViewFilters(ROW, { proposed_cancel: true }, none)).toBe(true);
    expect(matchesViewFilters(plain, { proposed_cancel: true }, none)).toBe(false);
    expect(matchesViewFilters(ROW, { state: "active" }, none)).toBe(true);
    expect(matchesViewFilters(ROW, { state: "cancelled" }, none)).toBe(false);
    const blocked = { ...ROW, id: 11, status: "rejected", review_state: "blocked",
      cancel_proposal: { ...ROW.cancel_proposal!, kind: "blocked" } } as KbFaq;
    expect(matchesViewFilters(blocked, { proposed_cancel: true }, none)).toBe(false);
  });

  it("FAQ cổng chặn (không ai huỷ) hiện “Cổng chặn” + lý do, không bao giờ “Huỷ”", () => {
    const blocked = { ...ROW, status: "rejected", review_state: "blocked", needs_review: false,
      cancel_proposal: { kind: "blocked", reason: "section_missing", detail: "không tìm thấy mục" } } as unknown as KbFaq;
    render(<FaqCancelProposalBadge row={blocked} />);
    expect(screen.getAllByText("Cổng chặn").length).toBeGreaterThan(0);
    const text = screen.getByTestId("faq-cancel-proposal").textContent ?? "";
    expect(text).toContain("không tìm thấy mục");
    expect(text).toContain("Không ai huỷ");
    expect(text).not.toContain("Đề xuất huỷ");
  });
});
