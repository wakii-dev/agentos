/**
 * Hai dấu hiệu quản trị của một phiếu duyệt (parity v2 `components/approvals/GovernanceBadges.tsx`):
 *   • {@link QuorumProgress} — "đã 1/2 người duyệt" khi phiếu cần nhiều người.
 *   • {@link EscalatedBadge} — phiếu vượt ngưỡng số tiền ⇒ cấp cao phải xem.
 *   • {@link ExternalContentBadge} — nội dung sắp gửi ra hãng ngoài dựa trên dữ liệu đọc
 *     từ hãng ngoài (spec mcp-external-gateway R-7).
 *
 * Thuần trình bày, chỉ semantic token (rules.md §3.7). Lý do tách file: cả dòng
 * danh sách và hộp quyết định đều hiện hai dấu hiệu này — một nguồn, không lệch.
 */
import { ShieldAlert, TriangleAlert, Users } from "lucide-react";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { EXTERNAL_CONTENT_HINT, EXTERNAL_CONTENT_LABEL } from "@/lib/approvalsApi";

const MSG = defineMessages({
  quorum: { id: "work.approvals.badges.quorum", defaultMessage: "Đã {got}/{need} người duyệt", description: "Tiến độ quorum; {got} đã duyệt / {need} cần" },
  escalatedTip: { id: "work.approvals.badges.escalated-tip", defaultMessage: "Số tiền vượt ngưỡng nên phiếu cần người duyệt cấp cao hơn.", description: "Giải thích huy hiệu Vượt ngưỡng" },
  escalated: { id: "work.approvals.badges.escalated", defaultMessage: "Vượt ngưỡng", description: "Huy hiệu phiếu vượt ngưỡng số tiền" },
  labelWithHint: { id: "work.approvals.badges.label-with-hint", defaultMessage: "{label}: {hint}", description: "aria-label huy hiệu = nhãn + giải thích (giữ dấu hai chấm)" },
});

/**
 * Trả `null` khi quorum tầm thường (`required ≤ 1`) để phiếu một-người-duyệt trông
 * y như trước — không thêm nhiễu thị giác.
 */
export function QuorumProgress({
  approvals,
  required,
  className,
}: {
  approvals?: number;
  required?: number;
  className?: string;
}) {
  const need = required ?? 1;
  if (need <= 1) return null;
  const got = approvals ?? 0;
  return (
    <span className={cn("inline-flex items-center gap-1 text-xs font-medium text-muted", className)}>
      <Users className="h-3 w-3" aria-hidden="true" />
      {t(MSG.quorum, { got, need })}
    </span>
  );
}

/** Nhãn "Vượt ngưỡng" — caller chỉ render khi `escalated` là true. */
export function EscalatedBadge({ className }: { className?: string }) {
  const tip = t(MSG.escalatedTip);
  return (
    <span
      title={tip}
      aria-label={t(MSG.labelWithHint, { label: t(MSG.escalated), hint: tip })}
      className={cn(
        "inline-flex items-center gap-1 rounded-full bg-status-warn-bg px-2 py-0.5 text-xs font-semibold text-status-warn",
        className,
      )}
    >
      <ShieldAlert className="h-3 w-3" aria-hidden="true" />
      {t(MSG.escalated)}
    </span>
  );
}

/**
 * Cờ "Nội dung từ bên ngoài" (R-7) — caller chỉ render khi `external_content` là true.
 * Chữ nằm ngay trên nhãn (không chỉ dựa vào màu) và lời giải thích đi qua `title` +
 * `aria-label` để trình đọc màn hình đọc được.
 */
export function ExternalContentBadge({ className }: { className?: string }) {
  return (
    <span
      title={t(EXTERNAL_CONTENT_HINT)}
      aria-label={t(MSG.labelWithHint, { label: t(EXTERNAL_CONTENT_LABEL), hint: t(EXTERNAL_CONTENT_HINT) })}
      className={cn(
        "inline-flex items-center gap-1 rounded-full bg-status-err-bg px-2 py-0.5 text-xs font-semibold text-status-err",
        className,
      )}
    >
      <TriangleAlert className="h-3 w-3" aria-hidden="true" />
      {t(EXTERNAL_CONTENT_LABEL)}
    </span>
  );
}
