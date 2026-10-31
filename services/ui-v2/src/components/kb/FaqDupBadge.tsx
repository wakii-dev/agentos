/**
 * Nhãn "Cần kiểm trùng" của một FAQ (spec kb-harness-hardening **R-11**).
 *
 * Hệ thống KHÔNG tự xoá/gộp FAQ gần trùng: hai câu đọc giống nhau có thể đang cho
 * hai quyền lợi khác nhau, nên cả hai VẪN được dùng để trả lời và người quyết định
 * là HR. Vì vậy nhãn này phải nói đủ ba thứ để quyết được ngay trên danh sách:
 * **giống cái nào** (`#id` + câu hỏi của FAQ đối ứng), **giống bao nhiêu** (điểm) và
 * **đang chờ ai xử lý** (chính cái nhãn).
 *
 * Câu hỏi đối ứng là chữ của BACKEND (`near_dup_question`, resolve từ
 * `kb_faq.near_dup_of`) — FE không tra lại danh sách để dựng nhãn thứ hai.
 * `near_dup_of` có thể là `null` khi FAQ đối ứng đã bị xoá (`ON DELETE SET NULL`):
 * cờ vẫn còn để HR tự xoá, nên nhãn vẫn hiện, chỉ không có liên kết cặp.
 *
 * Tách thành component riêng vì `FaqTab.tsx` sát trần 300 LOC (rules.md §6.2).
 */
import { Badge } from "@/components/ui";
import type { KbFaq } from "@/lib/kbFaqTypes";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  dupReview: { id: "kb.faq-dup-badge.dup-review", defaultMessage: "Cần kiểm trùng", description: "Badge FAQ nghi trùng" },
  similar: { id: "kb.faq-dup-badge.similar", defaultMessage: "giống {score}", description: "Mức giống; {score} = phần trăm" },
  withFaq: { id: "kb.faq-dup-badge.with-faq", defaultMessage: "với FAQ #{id}", description: "Nghi trùng với FAQ số; {id} = số FAQ" },
  partnerGone: { id: "kb.faq-dup-badge.partner-gone", defaultMessage: "FAQ đối ứng đã bị xoá — xoá cờ nếu không cần kiểm nữa.", description: "Khi FAQ đối ứng đã xoá" },
});

/** Bản tiếng Việt gốc của badge — chỉ để test so; giao diện dùng `t(MSG.dupReview)`. */
// eslint-disable-next-line no-restricted-syntax -- test-only Vietnamese reference (undefined in the prod build, never rendered)
export const DUP_REVIEW_LABEL = MSG.dupReview.defaultMessage as string;

/**
 * Điểm giống ở dạng người đọc được: cosine `[-1, 1]` → phần trăm làm tròn.
 * `null`/thiếu ⇒ `""` (không bao giờ in "null%"); CHECK của DB đã buộc cờ phải có
 * điểm, nên đây chỉ là chắn hiển thị cho bản backend cũ.
 */
export function dupScoreLabel(score: number | null | undefined): string {
  return typeof score === "number" && Number.isFinite(score)
    ? `${Math.round(score * 100)}%`
    : "";
}

export function FaqDupBadge({ row }: { row: KbFaq }) {
  if (!row.needs_dup_review) return null;
  const score = dupScoreLabel(row.near_dup_score);
  const partner = (row.near_dup_question ?? "").trim();
  return (
    <div className="mt-1 rounded-lg bg-status-warn-bg px-2 py-1 text-xs text-status-warn">
      <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.dupReview)}</Badge>
      {score && <span className="ml-1">{t(MSG.similar, { score })}</span>}
      {row.near_dup_of ? (
        <p className="mt-0.5">
          {t(MSG.withFaq, { id: row.near_dup_of })}
          {partner && <>: <span data-i18n="user-content">“{partner}”</span></>}
        </p>
      ) : (
        <p className="mt-0.5">{t(MSG.partnerGone)}</p>
      )}
    </div>
  );
}
