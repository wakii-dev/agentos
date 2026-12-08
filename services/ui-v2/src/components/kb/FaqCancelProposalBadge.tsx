/**
 * Nhãn phán quyết của cổng bám văn bản trên một FAQ AI sinh (#2769, góp ý HR mục 4.5).
 *
 * `proposed` — "Đề xuất huỷ": FAQ ở Mở kèm lý do để HR quyết: huỷ (có mã lý do, R-7), sửa
 * (cổng kiểm lại bản sửa), hoặc bước cuối duyệt kèm lý do vượt cổng (D-14). Trong lúc chờ,
 * FAQ không được dùng để trả lời.
 * `blocked` — "Cổng chặn": FAQ `rejected` mà không ai huỷ (không có chuỗi duyệt, không có mục
 * nguồn, hoặc dữ liệu trước #2769) — không bao giờ hiện là "Huỷ".
 * Lý do là chữ của SERVER (`cancel_proposal`), FE chỉ dịch mã (`gateReasonLabel`).
 */
import { Badge } from "@/components/ui";
import type { KbFaq } from "@/lib/kbFaqTypes";
import { gateReasonLabel } from "@/lib/kbFaqApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  proposed: { id: "kb.faq-cancel-proposal.proposed", defaultMessage: "Đề xuất huỷ", description: "Badge: cổng đề xuất huỷ FAQ, chờ HR quyết" },
  hint: { id: "kb.faq-cancel-proposal.hint", defaultMessage: "Cổng bám văn bản đề xuất huỷ: {reason}. Chưa dùng để trả lời. Huỷ nếu FAQ sai; sửa thì cổng kiểm lại bản sửa; nếu FAQ đúng, bước duyệt cuối duyệt kèm lý do vượt cổng.", description: "Giải thích đề xuất huỷ; {reason} = lý do của cổng" },
  blocked: { id: "kb.faq-cancel-proposal.blocked", defaultMessage: "Cổng chặn", description: "Badge: cổng chặn FAQ AI sinh, không ai huỷ" },
  blockedHint: { id: "kb.faq-cancel-proposal.blocked-hint", defaultMessage: "Cổng bám văn bản đã chặn FAQ AI sinh này: {reason}. Không ai huỷ; FAQ không được dùng để trả lời.", description: "Giải thích Cổng chặn; {reason} = lý do của cổng" },
});

/** Câu giải thích phán quyết của cổng — dùng chung cho danh sách và màn Sửa. */
export function cancelProposalText(row: Pick<KbFaq, "cancel_proposal">): string {
  const p = row.cancel_proposal;
  if (!p) return "";
  const reason = [p.reason ? gateReasonLabel(p.reason) : "", p.detail].filter(Boolean).join(" — ");
  return t(p.kind === "blocked" ? MSG.blockedHint : MSG.hint, { reason });
}

export function FaqCancelProposalBadge({ row }: { row: KbFaq }) {
  const p = row.cancel_proposal;
  if (!p) return null;
  return (
    <div className="mt-1 rounded-lg bg-status-warn-bg px-2 py-1 text-xs text-status-warn"
      data-testid="faq-cancel-proposal">
      <Badge className="bg-status-warn-bg text-status-warn">
        {t(p.kind === "blocked" ? MSG.blocked : MSG.proposed)}
      </Badge>
      <p className="mt-0.5" data-i18n="user-content">{cancelProposalText(row)}</p>
    </div>
  );
}
