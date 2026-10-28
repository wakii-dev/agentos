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
        <p className="font-semibold">Cổng bám văn bản chặn: {gate.message_vi || gate.reason}</p>
        {gate.mismatch && (
          <p className="mt-1">
            Chỗ lệch: <mark className="rounded bg-card px-1 text-status-err">{gate.mismatch}</mark>
          </p>
        )}
      </div>
      {canOverride ? (
        <div>
          <label htmlFor={id} className="text-xs font-medium text-ink">
            Lý do vượt cổng <span className="text-status-err">(bắt buộc)</span>
          </label>
          <textarea
            id={id} className={TEXTAREA_CLS} rows={3} maxLength={REASON_MAX} value={reason}
            onChange={(e) => onReason(e.target.value)}
            placeholder="Ví dụ: chữ OCR đọc sai số; đã đối chiếu bản giấy."
          />
          <p className="text-xs text-muted">
            {reason.length}/{REASON_MAX} · FAQ sẽ mang cờ “Đã vượt cổng” kèm người, thời điểm, lý do và
            kết quả cổng; chỉ số AI đếm riêng nhóm này.
          </p>
        </div>
      ) : (
        <p className="text-xs text-muted">
          Chỉ Trưởng bộ phận (bước duyệt cuối) được vượt cổng. Hãy sửa câu trả lời cho khớp văn bản gốc.
        </p>
      )}
    </div>
  );
}
