/**
 * MỘT hàng của tab FAQ v2 (spec kb-doc-faq-lifecycle R-50, mockup §7 `faqRow`):
 * mã + câu hỏi (mở lịch sử) + đáp án, "Cách hỏi cùng ý" (3 câu + "+n câu nữa"), nghi
 * trùng, thông tin huỷ (người huỷ theo nhãn vai R-27 + cấp lúc huỷ + mã lý do), gỡ,
 * vượt cổng; cột nguồn sinh, trạng thái R-2, cập nhật, thao tác (`FaqRowActions` —
 * duyệt nhanh, nút do server trao).
 */
import { useState } from "react";
import type { KbFaq } from "@/lib/kbFaqTypes";
import {
  cancelByText, faqCancelLevelCodeLabel, faqCodeOf, faqOriginKindLabel, faqRemovalCodeLabel,
  type FaqRoleLabels,
} from "@/lib/kbFaqLabels";
import { PARAPHRASES_SHOWN } from "@/lib/kbFaqFilters";
import { faqSectionLabel } from "@/lib/kbFaqApi";
import { fmtDateTime, fmtVersion } from "@/lib/format";
import { Linkify } from "@/components/kb/Linkify";
import { FaqDupBadge } from "@/components/kb/FaqDupBadge";
import { FaqCancelProposalBadge } from "@/components/kb/FaqCancelProposalBadge";
import { FaqRowActions } from "@/components/kb/FaqRowActions";
import { FaqStateBadge } from "@/components/kb/DocTreeFaqBits";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  noParaphrase: { id: "kb.faq-list-row.no-paraphrase", defaultMessage: "Chưa khai báo cách hỏi cùng ý.", description: "Khi FAQ chưa có câu hỏi diễn đạt khác" },
  paraphrases: { id: "kb.faq-list-row.paraphrases", defaultMessage: "Cách hỏi cùng ý ({n})", description: "Tiêu đề danh sách câu hỏi cùng ý; {n} = số câu" },
  collapse: { id: "kb.faq-list-row.collapse", defaultMessage: "Thu gọn", description: "Nút thu gọn danh sách" },
  more: { id: "kb.faq-list-row.more", defaultMessage: "+ {n} câu nữa", description: "Nút hiện thêm câu hỏi cùng ý; {n} = số câu còn ẩn" },
  cancelledBy: { id: "kb.faq-list-row.cancelled-by", defaultMessage: "Huỷ bởi {who}", description: "Thông tin huỷ; {who} = nhãn vai người huỷ" },
  removed: { id: "kb.faq-list-row.removed", defaultMessage: "Gỡ · {reason}", description: "Thông tin gỡ; {reason} = nhãn lý do gỡ" },
  overridden: { id: "kb.faq-list-row.overridden", defaultMessage: "Đã vượt cổng bám văn bản", description: "FAQ đã vượt cổng bám văn bản (theo sau có thể là lý do)" },
  historyAria: { id: "kb.faq-list-row.history-aria", defaultMessage: "Xem chi tiết và lịch sử {code}", description: "aria-label nút mở lịch sử FAQ; {code} = mã FAQ" },
  manual: { id: "kb.faq-list-row.manual", defaultMessage: "sửa tay", description: "Nguồn FAQ cũ: sửa tay" },
  auto: { id: "kb.faq-list-row.auto", defaultMessage: "tự sinh", description: "Nguồn FAQ cũ: tự sinh" },
});

const LINK_BTN = "text-xs font-medium text-accent hover:underline focus:outline-none " +
  "focus-visible:ring-2 focus-visible:ring-accent";

/** "Cách hỏi cùng ý": 3 câu đầu + "+n câu nữa" / "Thu gọn". */
export function FaqParaphrases({ items, faqId }: { items: string[]; faqId: number }) {
  const [expanded, setExpanded] = useState(false);
  if (items.length === 0) {
    return <p className="mt-2 text-xs text-muted">{t(MSG.noParaphrase)}</p>;
  }
  const more = items.length - PARAPHRASES_SHOWN;
  const shown = expanded ? items : items.slice(0, PARAPHRASES_SHOWN);
  return (
    <div className="mt-2 rounded-xl bg-card-2 px-3 py-2 text-xs" data-testid={`faq-paraphrases-${faqId}`}>
      <p className="font-semibold text-ink">{t(MSG.paraphrases, { n: items.length })}</p>
      <ul className="mt-1 list-disc pl-5 text-muted" data-i18n="user-content">
        {shown.map((p, i) => <li key={`${i}-${p}`}>{p}</li>)}
      </ul>
      {more > 0 && (
        <button type="button" className={LINK_BTN} aria-expanded={expanded}
          onClick={() => setExpanded((v) => !v)}>
          {expanded ? t(MSG.collapse) : t(MSG.more, { n: more })}
        </button>
      )}
    </div>
  );
}

/** Lý do vượt cổng — `gate_override` là `{by, reason, verdict}` do server ghi. */
function overrideReason(row: KbFaq): string {
  const reason = row.gate_override?.reason;
  return typeof reason === "string" ? reason : "";
}

function Outcome({ row, labels }: { row: KbFaq; labels: FaqRoleLabels }) {
  return (
    <div className="mt-1 flex flex-col gap-1 text-xs">
      <FaqDupBadge row={row} />
      <FaqCancelProposalBadge row={row} />
      {row.cancel_reason_code && (
        <p className="text-status-err" data-testid={`faq-cancel-${row.id}`}>
          {t(MSG.cancelledBy, { who: cancelByText(row.cancel_by, labels) })}
          {row.cancel_level ? ` (${faqCancelLevelCodeLabel(row.cancel_level)})` : ""}
          {" · "}<code>{row.cancel_reason_code}</code>
          {row.cancel_note ? ` — ${row.cancel_note}` : ""}
        </p>
      )}
      {row.removal_code && (
        <p className="text-muted">
          {t(MSG.removed, { reason: faqRemovalCodeLabel(row.removal_code) })} · <code>{row.removal_code}</code>
          {row.removal_note ? ` — ${row.removal_note}` : ""}
        </p>
      )}
      {row.gate_override && (
        <p className="text-status-err">
          {t(MSG.overridden)}{overrideReason(row) ? ` — ${overrideReason(row)}` : ""}
        </p>
      )}
    </div>
  );
}

export function FaqListRow({ row, labels, categoryLabel, onEdit, onHistory }: {
  row: KbFaq;
  labels: FaqRoleLabels;
  categoryLabel?: string | null;
  onEdit: (faqId: number, row: KbFaq) => void;
  onHistory: (faqId: number, code: string) => void;
}) {
  const code = faqCodeOf(row);
  return (
    <tr className="border-t border-line-soft align-top" data-testid={`faq-row-${row.id}`}>
      <td className="px-4 py-3">
        <p className="font-mono text-xs text-muted">{code}</p>
        <button type="button" onClick={() => onHistory(row.id, code)}
          className="text-left font-medium text-ink hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          aria-label={t(MSG.historyAria, { code })} data-testid={`faq-history-${row.id}`} data-i18n="user-content">
          {row.question}
        </button>
        <p className="mt-1 line-clamp-3 text-xs text-muted" data-i18n="user-content">
          {/* R-14: URL trong đáp án FAQ phải bấm được. */}
          <Linkify text={row.answer} />
        </p>
        <FaqParaphrases items={row.paraphrases ?? []} faqId={row.id} />
        <Outcome row={row} labels={labels} />
      </td>
      <td className="px-4 py-3 text-xs text-muted">
        <p className="text-ink">{row.origin_kind ? faqOriginKindLabel(row.origin_kind)
          : row.origin === "manual" ? t(MSG.manual) : t(MSG.auto)}</p>
        {(categoryLabel ?? row.category_label) && <p>{categoryLabel ?? row.category_label}</p>}
        {/* R-5: nhãn mục do server dựng (sạch toạ độ ô), không phải thang mục thô. */}
        <p>{faqSectionLabel(row.section_label, row.section_path) || "—"}</p>
      </td>
      <td className="px-4 py-3" data-testid={`faq-status-${row.id}`}>
        <FaqStateBadge row={row} />
        <p className="mt-1 text-xs text-muted">{fmtVersion(row.revision)}</p>
      </td>
      <td className="px-4 py-3 text-xs text-muted">
        <p>{fmtDateTime(row.updated_at)}</p>
        {row.edited_by && <p>{row.edited_by}</p>}
      </td>
      <td className="px-4 py-3">
        <FaqRowActions row={row} code={code} onEdit={onEdit} />
      </td>
    </tr>
  );
}
