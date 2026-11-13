/**
 * Khối "cổng bám văn bản chặn" dùng chung cho Duyệt · Sửa · Thêm FAQ (R-10, R-10b, D-14).
 *
 * Hiện NGUYÊN VĂN chỗ lệch (`mismatch`) và lý do của backend. Ô "Lý do vượt cổng" chỉ
 * có khi server cho người này vượt cổng (`canOverride` lấy từ `allowed_actions` hoặc từ
 * quyền ở bước cuối của chuỗi); Cấp 1 chỉ thấy lời khuyên sửa lại câu trả lời.
 */
import { useId } from "react";
import type { KbGateBlocked } from "@/lib/kbFaqTypes";
import { REASON_MAX } from "@/components/kb/FaqGateFlow";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  blocked: { id: "kb.faq-gate-panel.blocked", defaultMessage: "Cổng bám văn bản chặn: {reason}", description: "Cổng chặn; {reason} = câu của server" },
  mismatch: { id: "kb.faq-gate-panel.mismatch", defaultMessage: "Chỗ lệch:", description: "Nhãn chỗ lệch" },
  reason: { id: "kb.faq-gate-panel.reason", defaultMessage: "Lý do vượt cổng", description: "Nhãn ô lý do" },
  required: { id: "kb.faq-gate-panel.required", defaultMessage: "(bắt buộc)", description: "Đánh dấu bắt buộc" },
  ph: { id: "kb.faq-gate-panel.ph", defaultMessage: "Ví dụ: chữ OCR đọc sai số; đã đối chiếu bản giấy.", description: "Ví dụ lý do" },
  counter: { id: "kb.faq-gate-panel.counter", defaultMessage: "{len}/{max} · FAQ sẽ mang cờ “Đã vượt cổng” kèm người, thời điểm, lý do và kết quả cổng; chỉ số AI đếm riêng nhóm này.", description: "Bộ đếm ký tự + giải thích cờ vượt cổng" },
  leadOnly: { id: "kb.faq-gate-panel.lead-only", defaultMessage: "Chỉ Trưởng bộ phận (bước duyệt cuối) được vượt cổng. Hãy sửa câu trả lời cho khớp văn bản gốc.", description: "Không có quyền vượt cổng" },
});

const TEXTAREA_CLS =
  "mt-1 w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function FaqGatePanel({ gate, canOverride, reason, onReason }: {
  gate: KbGateBlocked;
  canOverride: boolean;
  reason: string;
  onReason: (v: string) => void;
}) {
  const id = useId();
  return (
    <div className="flex flex-col gap-2" data-testid="faq-gate-panel">
      <div className="rounded-xl bg-status-err-bg px-4 py-3 text-sm text-status-err" role="alert">
        <p className="font-semibold">{t(MSG.blocked, { reason: gate.message_vi || gate.reason })}</p>
        {gate.mismatch && (
          <p className="mt-1">
            {t(MSG.mismatch)} <mark className="rounded bg-card px-1 text-status-err" data-i18n="user-content">{gate.mismatch}</mark>
          </p>
        )}
      </div>
      {canOverride ? (
        <div>
          <label htmlFor={id} className="text-xs font-medium text-ink">
            {t(MSG.reason)} <span className="text-status-err">{t(MSG.required)}</span>
          </label>
          <textarea
            id={id} className={TEXTAREA_CLS} rows={3} maxLength={REASON_MAX} value={reason}
            onChange={(e) => onReason(e.target.value)}
            placeholder={t(MSG.ph)}
          />
          <p className="text-xs text-muted">
            {t(MSG.counter, { len: reason.length, max: REASON_MAX })}
          </p>
        </div>
      ) : (
        <p className="text-xs text-muted">
          {t(MSG.leadOnly)}
        </p>
      )}
    </div>
  );
}
