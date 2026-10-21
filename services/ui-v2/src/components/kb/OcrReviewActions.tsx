/**
 * Nút duyệt văn bản OCR trong tab "Văn bản" (spec kb-ocr-scanned-pdf R-8 · T-8).
 *
 * Văn bản OCR dừng ở `ocr_review` nên CHƯA thể thành căn cứ trả lời (R-7) — đây là
 * bề mặt duy nhất đưa nó sang `ready` (Duyệt) hoặc `archived` (Bỏ), và backend ghi
 * `kb_gate_log` cho mỗi quyết định.
 *
 * Cùng khuôn với `FaqRowActions` trong `FaqTab.tsx`: một mutation cho cả hai hành
 * động, nút tự khoá khi đang gửi, lỗi hiện ngay tại dòng (không toast, không im
 * lặng). Quyền THỰC SỰ do backend chốt (`require_permission("kb.admin")`); nơi gọi
 * chỉ ẩn nút khi server đã nói rõ là không có quyền.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
// Helper chung để lấy câu tiếng Việt backend trả trong 422/409 — tên theo module
// nó sinh ra (FAQ), KHÔNG copy bản thứ hai cho tab văn bản (rules.md §6.4 DRY).
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type { KbOcrReviewDecision } from "@/lib/kbTypes";
import { Button } from "@/components/ui";

/** Chỉ dùng khi backend không kèm lý do — lý do thật (409/422) luôn được hiện nguyên văn. */
const FALLBACK: Record<KbOcrReviewDecision, string> = {
  ready: "Không duyệt được văn bản — vui lòng thử lại.",
  archived: "Không bỏ được văn bản — vui lòng thử lại.",
};

export function OcrReviewActions({
  documentId, title,
}: { documentId: number; title: string }) {
  const qc = useQueryClient();
  const [error, setError] = useState("");

  const review = useMutation({
    mutationFn: (decision: KbOcrReviewDecision) => kbApi.reviewOcrDocument(documentId, decision),
    onMutate: () => setError(""),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["kb", "documents"] });
      // Quyết định duyệt được ghi vào kb_gate_log ⇒ tab "Nhật ký cổng" phải tươi lại.
      qc.invalidateQueries({ queryKey: ["kb", "gate-log"] });
    },
    onError: (err, decision) => setError(faqErrorMessage(err, FALLBACK[decision])),
  });

  return (
    <div className="flex flex-col gap-1" aria-busy={review.isPending}>
      <div className="flex flex-wrap gap-1">
        {/* `decision` là status đích của backend (doc_ingest.OCR_REVIEW_DECISIONS),
            nhãn tiếng Việt chỉ là chữ trên nút. */}
        <Button
          variant="ghost"
          className="px-2 py-1 text-xs"
          disabled={review.isPending}
          aria-label={`Duyệt văn bản OCR: ${title}`}
          onClick={() => review.mutate("ready")}
        >
          <Check className="h-3.5 w-3.5" aria-hidden="true" />
          Duyệt
        </Button>
        <Button
          variant="ghost"
          className="px-2 py-1 text-xs"
          disabled={review.isPending}
          aria-label={`Bỏ văn bản OCR: ${title}`}
          onClick={() => review.mutate("archived")}
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
          Bỏ
        </Button>
      </div>
      {review.isPending && <p className="text-xs text-muted">Đang gửi quyết định…</p>}
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}
    </div>
  );
}
