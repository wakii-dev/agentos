import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { DUP_REVIEW_LABEL, FaqDupBadge, dupScoreLabel } from "@/components/kb/FaqDupBadge";
import type { KbFaq } from "@/lib/kbFaqTypes";

/**
 * Nhãn "Cần kiểm trùng" (spec kb-harness-hardening **R-11**).
 *
 * Ba tính chất được chốt ở đây, đều là lý do R-11 tồn tại:
 *
 *  1. FAQ nghi trùng hiện ĐỦ cặp + điểm ⇒ HR quyết được ngay trên danh sách, không
 *     phải mở từng FAQ để so;
 *  2. không có cờ ⇒ KHÔNG hiện gì — cờ này không phải trạng thái của mọi FAQ;
 *  3. câu hỏi đối ứng là chữ của backend; cặp bị xoá (`near_dup_of === null`) vẫn
 *     hiện nhãn (cờ còn, chỉ không còn liên kết) thay vì câm lặng.
 */

function faq(over: Partial<KbFaq> = {}): KbFaq {
  return {
    id: 12, question: "Phụ cấp xăng xe nhà thuốc bao nhiêu?",
    answer: "500.000 đồng mỗi tháng.", answer_spans: [], paraphrases: [],
    section_path: "Điều 5", source_document_id: 7, section_id: 9,
    origin: "generated", status: "published", needs_review: false,
    needs_review_reason: null, effective_from: null, effective_to: null,
    published_by: "gate:v3", published_at: null, reject_reason: null,
    retract_reason: null, revision: 1, edited_by: null, edited_at: null,
    created_at: "2026-10-01T00:00:00Z", updated_at: "2026-10-10T00:00:00Z",
    has_embedding: true, doc_code: "QĐ-2026-311", document_title: "Quy định phụ cấp",
    document_status: "ready", scope_ids: [3], unhelpful_total: 0, ...over,
  };
}

describe("FaqDupBadge — R-11", () => {
  it("hiện nhãn + điểm + cặp để HR quyết được ngay trên danh sách", () => {
    render(<FaqDupBadge row={faq({
      needs_dup_review: true, near_dup_of: 11, near_dup_score: 0.93,
      near_dup_question: "Phụ cấp xăng xe shop bao nhiêu?",
    })} />);
    expect(screen.getByText(DUP_REVIEW_LABEL)).toBeTruthy();
    expect(screen.getByText(/giống 93%/)).toBeTruthy();
    expect(screen.getByText(/FAQ #11/)).toBeTruthy();
    expect(screen.getByText(/Phụ cấp xăng xe shop bao nhiêu\?/)).toBeTruthy();
  });

  it("FAQ không nghi trùng thì không hiện gì", () => {
    const { container } = render(<FaqDupBadge row={faq()} />);
    expect(container.innerHTML).toBe("");
  });

  it("cặp đã bị xoá (near_dup_of null) vẫn hiện nhãn, nói rõ không còn đối ứng", () => {
    render(<FaqDupBadge row={faq({
      needs_dup_review: true, near_dup_of: null, near_dup_score: 0.91,
      near_dup_question: null,
    })} />);
    expect(screen.getByText(DUP_REVIEW_LABEL)).toBeTruthy();
    expect(screen.getByText(/đã bị xoá/)).toBeTruthy();
    expect(screen.queryByText(/FAQ #/)).toBeNull();
  });

  it("thiếu điểm (bản backend cũ) thì bỏ phần điểm, không in null%", () => {
    render(<FaqDupBadge row={faq({ needs_dup_review: true, near_dup_of: 11 })} />);
    expect(screen.getByText(DUP_REVIEW_LABEL)).toBeTruthy();
    expect(screen.queryByText(/giống/)).toBeNull();
    expect(screen.queryByText(/NaN|null|undefined/)).toBeNull();
  });

  it("điểm cosine thành phần trăm làm tròn; giá trị không dùng được ⇒ rỗng", () => {
    expect(dupScoreLabel(0.9)).toBe("90%");
    expect(dupScoreLabel(0.935)).toBe("94%");
    expect(dupScoreLabel(1)).toBe("100%");
    expect(dupScoreLabel(null)).toBe("");
    expect(dupScoreLabel(undefined)).toBe("");
    expect(dupScoreLabel(Number.NaN)).toBe("");
  });
});
