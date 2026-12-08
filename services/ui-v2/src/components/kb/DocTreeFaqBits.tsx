/**
 * Mảnh hiển thị MỘT hàng FAQ dùng chung giữa cây Văn bản → FAQ và tab FAQ (spec
 * kb-doc-faq-lifecycle R-2, R-18, R-20): nhãn trạng thái R-2, nguồn sinh + cờ (nghi
 * trùng, đã vượt cổng, cần xem lại), thông tin huỷ / gỡ, người sửa gần nhất.
 */
import type { KbFaq } from "@/lib/kbFaqTypes";
import { faqStatusLabel, faqStatusTone } from "@/lib/kbFaqApi";
import {
  faqLifecycleLabel, faqLifecycleTone, faqOriginKindLabel, faqRemovalCodeLabel,
} from "@/lib/kbFaqLabels";
import { Badge } from "@/components/ui";
import { FaqDupBadge } from "@/components/kb/FaqDupBadge";
import { FaqCancelProposalBadge } from "@/components/kb/FaqCancelProposalBadge";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  manual: { id: "kb.doc-tree-faq-bits.manual", defaultMessage: "sửa tay", description: "Nguồn FAQ cũ" },
  auto: { id: "kb.doc-tree-faq-bits.auto", defaultMessage: "tự sinh", description: "Nguồn FAQ cũ" },
  overridden: { id: "kb.doc-tree-faq-bits.overridden", defaultMessage: "Đã vượt cổng", description: "Badge" },
  needsReview: { id: "kb.doc-tree-faq-bits.needs-review", defaultMessage: "Cần xem lại", description: "Badge" },
  cancelled: { id: "kb.doc-tree-faq-bits.cancelled", defaultMessage: "Huỷ", description: "Tiền tố thông tin huỷ" },
  removed: { id: "kb.doc-tree-faq-bits.removed", defaultMessage: "Gỡ · {reason}", description: "Thông tin gỡ" },
  lastEdit: { id: "kb.doc-tree-faq-bits.last-edit", defaultMessage: "Sửa gần nhất: {who}", description: "Người sửa gần nhất" },
});

/** Nhãn 5 trạng thái R-2 do server tính (`review_state`); `null` (chuỗi mơ hồ) ⇒ nhãn thô của `status`. */
export function FaqStateBadge({ row }: { row: KbFaq }) {
  const state = row.review_state ?? null;
  return state
    ? <Badge className={faqLifecycleTone(state)}>{faqLifecycleLabel(state)}</Badge>
    : <Badge className={faqStatusTone(row.status)}>{faqStatusLabel(row.status)}</Badge>;
}

/** Nguồn sinh + các cờ của hàng. */
export function FaqRowFlags({ row }: { row: KbFaq }) {
  return (
    <div className="flex flex-col gap-1 text-xs text-muted">
      <span>{row.origin_kind ? faqOriginKindLabel(row.origin_kind)
        : row.origin === "manual" ? t(MSG.manual) : t(MSG.auto)}</span>
      <div className="flex flex-wrap gap-1">
        {row.gate_override && (
          <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.overridden)}</Badge>
        )}
        {row.needs_review && !row.cancel_proposal && <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.needsReview)}</Badge>}
      </div>
      {/* R-11: nghi trùng — cả hai vẫn trả lời, người quyết. */}
      <FaqDupBadge row={row} />
      {/* #2769: cổng đề xuất huỷ — HR quyết. */}
      <FaqCancelProposalBadge row={row} />
    </div>
  );
}

/** Thông tin huỷ / gỡ + người sửa gần nhất. */
export function FaqRowOutcome({ row }: { row: KbFaq }) {
  return (
    <div className="flex flex-col gap-0.5 text-xs">
      {row.cancel_reason_code && (
        <span className="text-status-err">
          {t(MSG.cancelled)} · <code>{row.cancel_reason_code}</code>
          {row.cancel_note ? ` — ${row.cancel_note}` : ""}
        </span>
      )}
      {row.removal_code && (
        <span className="text-muted">
          {t(MSG.removed, { reason: faqRemovalCodeLabel(row.removal_code) })}
          {row.removal_note || row.retract_reason ? ` — ${row.removal_note || row.retract_reason}` : ""}
        </span>
      )}
      {row.edited_by && <span className="text-muted">{t(MSG.lastEdit, { who: row.edited_by })}</span>}
    </div>
  );
}
