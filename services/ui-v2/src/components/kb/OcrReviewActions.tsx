/**
 * Bộ nút duyệt OCR của một văn bản theo vòng đời (spec kb-ocr-scanned-pdf R-8 +
 * kb-doc-faq-lifecycle UC3/UC4, R-12).
 *
 * Văn bản OCR dừng ở Chờ duyệt OCR nên CHƯA thể thành căn cứ trả lời — đây là bề mặt
 * đưa nó sang Chờ hiệu lực/Hiệu lực (Duyệt) hoặc Từ chối OCR (trạng thái cuối), backend
 * ghi `kb_gate_log` cho mỗi quyết định.
 *
 * Nút = `allowed` (từ `allowed_actions` của hàng — server tính): `ocr_approve` ⇒ Duyệt
 * (gửi `row_version`), `ocr_edit` ⇒ Sửa chữ OCR, `ocr_reject` ⇒ Từ chối OCR (hộp xác
 * nhận). Ngày hết hiệu lực ≤ hôm nay (BR-07) ⇒ server không trao `ocr_approve`; màn nói
 * rõ lý do cho người còn thao tác được. Nơi gắn duy nhất (v2 R-30): tab "Nội dung đã trích"
 * của trang chi tiết (`DocContentReview`) — danh sách văn bản không có nút duyệt OCR.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, PenLine, X } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { Button } from "@/components/ui";
import { DocLifecycleOcrRejectDialog, DocLifecycleOcrTextDialog } from "@/components/kb/DocLifecycleOcrDialogs";
import { docWriteError, todayLocal } from "@/components/kb/DocLifecycleShared";

/** Cột vòng đời cần cho duyệt OCR (lấy từ hàng văn bản API trả). */
export interface OcrLifecycleProps {
  rowVersion: number;
  effectiveTo: string | null;
  /** Nút người xem được bấm — từ `allowed_actions` của hàng (server). */
  allowed: { approve: boolean; reject: boolean; edit: boolean };
  /** Làm tươi hàng sau khi ghi / khi 409 `STALE_VERSION`. */
  onChanged: () => void;
}

const BTN = "px-2 py-1 text-xs";

export function OcrReviewActions({
  documentId, title, lifecycle,
}: { documentId: number; title: string; lifecycle: OcrLifecycleProps }) {
  const qc = useQueryClient();
  const [error, setError] = useState("");
  const [dialog, setDialog] = useState<"text" | "reject" | null>(null);

  const approve = useMutation({
    mutationFn: () => kbApi.reviewOcrDocument(documentId, "ready", { row_version: lifecycle.rowVersion }),
    onMutate: () => setError(""),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["kb", "documents"] });
      // Quyết định duyệt được ghi vào kb_gate_log ⇒ tab "Nhật ký cổng" phải tươi lại.
      qc.invalidateQueries({ queryKey: ["kb", "gate-log"] });
      lifecycle.onChanged();
    },
    onError: (err) => {
      const out = docWriteError(err, "Không duyệt được văn bản — vui lòng thử lại.");
      setError(out.message);
      if (out.stale) lifecycle.onChanged();
    },
  });

  const { allowed } = lifecycle;
  const expiryPassed = !!lifecycle.effectiveTo && lifecycle.effectiveTo <= todayLocal();

  return (
    <div className="flex flex-col gap-1" aria-busy={approve.isPending}>
      <div className="flex flex-wrap gap-1">
        {allowed.approve && (
          <Button variant="ghost" className={BTN} disabled={approve.isPending}
            aria-label={`Duyệt văn bản OCR: ${title}`} onClick={() => approve.mutate()}>
            <Check className="h-3.5 w-3.5" aria-hidden="true" />
            Duyệt OCR
          </Button>
        )}
        {allowed.edit && (
          <Button variant="ghost" className={BTN} disabled={approve.isPending}
            aria-label={`Sửa chữ OCR: ${title}`} onClick={() => setDialog("text")}>
            <PenLine className="h-3.5 w-3.5" aria-hidden="true" />
            Sửa chữ OCR
          </Button>
        )}
        {allowed.reject && (
          <Button variant="ghost" className={BTN} disabled={approve.isPending}
            aria-label={`Từ chối duyệt OCR: ${title}`} onClick={() => setDialog("reject")}>
            <X className="h-3.5 w-3.5" aria-hidden="true" />
            Từ chối OCR
          </Button>
        )}
      </div>
      {!allowed.approve && expiryPassed && (
        <p className="max-w-xs text-xs text-status-warn">
          Chưa duyệt được: ngày hết hiệu lực ({lifecycle.effectiveTo}) không sau hôm nay — sửa ngày trước.
        </p>
      )}
      {dialog === "text" && (
        <DocLifecycleOcrTextDialog
          documentId={documentId} title={title}
          onClose={() => setDialog(null)} onChanged={lifecycle.onChanged}
        />
      )}
      {dialog === "reject" && (
        <DocLifecycleOcrRejectDialog
          documentId={documentId} title={title} rowVersion={lifecycle.rowVersion}
          onClose={() => setDialog(null)} onChanged={lifecycle.onChanged}
        />
      )}
      {approve.isPending && <p className="text-xs text-muted">Đang gửi quyết định…</p>}
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}
    </div>
  );
}
