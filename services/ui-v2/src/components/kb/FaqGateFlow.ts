/**
 * Một chỗ đọc kết quả của MỌI thao tác ghi FAQ (spec kb-doc-faq-lifecycle R-10b, R-17, D-12).
 *
 * Mọi nút / hộp thoại ghi FAQ đi qua đây để ba lối lỗi được xử lý giống nhau:
 *  - **409 `STALE_VERSION`** — bản ghi đã được người khác xử lý: không ghi đè, nói
 *    "Đã được {người} xử lý lúc {giờ}" và TẢI LẠI dòng (invalidate), không xoá chữ
 *    người dùng đang nhập;
 *  - **422 `GATE_BLOCKED`** — cổng bám văn bản chặn: trả `mismatch` để màn hiện chỗ
 *    lệch; vượt cổng chỉ mời khi SERVER cho (`override_gate` trong `allowed_actions`);
 *  - còn lại — câu tiếng Việt của backend (`faqErrorMessage`).
 */
import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { faqErrorMessage, gateBlockedOf, kbFaqApi, staleVersionOf } from "@/lib/kbFaqApi";
import type { KbFaq, KbFaqGateOverride, KbGateBlocked } from "@/lib/kbFaqTypes";
import { staleVersionText } from "@/lib/kbFaqLabels";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  error: { id: "kb.faq-gate-flow.error", defaultMessage: "Không duyệt được FAQ.", description: "Lỗi duyệt FAQ" },
  overrideRefused: { id: "kb.faq-gate-flow.override-refused", defaultMessage: "Chưa lưu được: cổng bám văn bản vẫn chặn sau khi vượt cổng. Sửa đáp án cho khớp văn bản gốc rồi lưu lại.", description: "Đã gửi vượt cổng nhưng server vẫn trả cổng chặn" },
});

/** Trần lý do vượt cổng / huỷ / gỡ (backend chốt 500). */
export const REASON_MAX = 500;

export interface WriteError {
  /** Câu hiện cho người dùng. */
  message: string;
  /** 409 — đã làm mới dữ liệu, người dùng xem lại rồi thao tác tiếp. */
  stale: boolean;
  /** 422 cổng bám văn bản — có `mismatch`. */
  gate: KbGateBlocked | null;
}

export function readWriteError(err: unknown, fallback: string): WriteError {
  const stale = staleVersionOf(err);
  if (stale) {
    return { message: staleVersionText(stale.edited_by, stale.updated_at), stale: true, gate: null };
  }
  const gate = gateBlockedOf(err);
  return { message: faqErrorMessage(err, fallback), stale: false, gate };
}

/**
 * Câu lỗi hiện dưới form Sửa / Thêm FAQ sau một lần lưu hỏng; `null` khi khối cổng chặn
 * đã nói đủ. Đã gửi vượt cổng mà server vẫn chặn thì PHẢI có câu: khối cổng chặn giữ
 * nguyên y như trước, người dùng thấy nút "không phản hồi" (#2749).
 */
export function saveErrorText(failure: WriteError, overrideSent: boolean): string | null {
  if (!failure.gate) return failure.message;
  return overrideSent ? t(MSG.overrideRefused) : null;
}
/** Làm mới mọi thứ một quyết định trên FAQ chạm tới (cây, danh sách, hàng chờ, nhật ký). */
export function refreshFaqViews(qc: QueryClient): void {
  qc.invalidateQueries({ queryKey: ["kb", "faq"] });
  qc.invalidateQueries({ queryKey: ["kb", "approval"] });
  qc.invalidateQueries({ queryKey: ["kb", "gate-log"] });
  qc.invalidateQueries({ queryKey: ["kb", "documents"] });
  qc.invalidateQueries({ queryKey: ["kb", "worklist"] });
}

export function useFaqRefresh(): () => void {
  const qc = useQueryClient();
  return () => refreshFaqViews(qc);
}

/** Server cho vượt cổng ở hàng này (chỉ người giữ bước cuối — D-14). */
export const canOverrideGate = (row: Pick<KbFaq, "allowed_actions">) =>
  (row.allowed_actions ?? []).includes("override_gate");

/** Legacy rows can render, but a write needs the version the viewer read. */
export function requireFaqRowVersion(version: number | undefined): number {
  if (version === undefined || !Number.isInteger(version) || version < 1) {
    throw new Error("Missing FAQ row_version");
  }
  return version;
}

/**
 * Duyệt một FAQ. Hàng trong chuỗi ⇒ `approveFaq` (Cấp 1 → Chờ duyệt; Cấp 2 → Đã duyệt);
 * hàng ngoài chuỗi (tenant chưa cấu hình) ⇒ `restoreFaq` (chạy lại cổng) — phân biệt
 * bằng `approval_stage_id` của server, không bằng `status`. Luôn gửi `row_version`.
 */
export async function approveRequest(row: KbFaq, override?: KbFaqGateOverride): Promise<KbFaq> {
  const version = requireFaqRowVersion(row.row_version);
  return row.approval_stage_id != null
    ? kbFaqApi.approveFaq(row.id, "", version, override ?? {})
    : kbFaqApi.restoreFaq(row.id, version);
}

export function useFaqApprove(row: KbFaq, handlers: {
  onDone?: (saved: KbFaq) => void;
  onError: (e: WriteError) => void;
}) {
  const refresh = useFaqRefresh();
  return useMutation({
    mutationFn: (override?: KbFaqGateOverride) => approveRequest(row, override),
    onSuccess: (saved) => { refresh(); handlers.onDone?.(saved); },
    onError: (err) => {
      const e = readWriteError(err, t(MSG.error));
      if (e.stale) refresh();
      handlers.onError(e);
    },
  });
}
