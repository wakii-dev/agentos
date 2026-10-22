/**
 * Thao tác của MỘT bước duyệt: duyệt/từ chối từng câu · phát hành cả văn bản.
 *
 * Tách khỏi `FaqApprovalBar.tsx` khi R-13 thêm biểu ngữ D-A2 + trạng thái "không ai
 * quyết được" vào đó (file đã ở đúng trần 300 LOC, rules.md §6.2). Ranh giới tách
 * theo đúng chỗ R-13 chạm: **chọn/chẩn đoán bước** ở `FaqApprovalBar`, **thi hành
 * quyết định của bước** ở đây. Không đổi hành vi nào khi tách.
 *
 * Ba thứ quyết định nút nào tồn tại, cả ba là DỮ LIỆU của bước: `can_act` (có vai ⇒
 * mới Duyệt/Từ chối) · `can_edit_here` (bước được sửa ⇒ mới có Sửa) · `granularity`
 * (`per_question` duyệt từng câu · `per_document` phát hành cả bộ FAQ của một văn
 * bản trong một quyết định).
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { faqErrorMessage, faqStatusLabel, faqStatusTone, kbFaqApi } from "@/lib/kbFaqApi";
import type { KbApprovalStage, KbFaq } from "@/lib/kbFaqTypes";
import { Badge, Button, TextInput } from "@/components/ui";

export interface ApprovalActionProps {
  /** Mở form sửa FAQ (chỉ gọi ở bước có `can_edit_here`). */
  onEdit?: (faqId: number) => void;
  /** Mở hộp "Yêu cầu chỉnh sửa" — đường trả nội dung về người soạn. */
  onRequestChanges?: (faq: KbFaq) => void;
}

const BTN = "px-2 py-1 text-xs";

/** Nhãn văn bản nguồn — nhãn do API trả, FE không tự cắt chuỗi. */
export function docLabel(row: KbFaq): string {
  return row.doc_code || row.document_title || `Văn bản #${row.source_document_id ?? "—"}`;
}

/** Làm mới mọi thứ một quyết định duyệt chạm tới: hàng chờ, danh sách FAQ, nhật ký. */
export function useRefreshApproval(): () => void {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["kb", "approval"] });
    qc.invalidateQueries({ queryKey: ["kb", "faq"] });
    qc.invalidateQueries({ queryKey: ["kb", "gate-log"] });
  };
}

/** Nhãn trạng thái FAQ — dùng lại thang màu/nhãn chung, không tự đặt. */
export function FaqStatusBadge({ status }: { status: string }) {
  return <Badge className={faqStatusTone(status)}>{faqStatusLabel(status)}</Badge>;
}

/** Duyệt / từ chối MỘT câu — chỉ ở bước `per_question`. */
export function QuestionActions({ row, stage, onEdit, onRequestChanges }: ApprovalActionProps & {
  row: KbFaq; stage: KbApprovalStage;
}) {
  const refresh = useRefreshApproval();
  const [reason, setReason] = useState<string | null>(null);
  const [error, setError] = useState("");

  const approve = useMutation({
    mutationFn: () => kbFaqApi.approveFaq(row.id),
    onMutate: () => setError(""), onSuccess: refresh,
    onError: (err) => setError(faqErrorMessage(err, "Không duyệt được câu này.")),
  });
  const reject = useMutation({
    mutationFn: () => kbFaqApi.rejectFaq(row.id, (reason ?? "").trim()),
    onMutate: () => setError(""), onSuccess: () => { setReason(null); refresh(); },
    onError: (err) => setError(faqErrorMessage(err, "Không từ chối được câu này.")),
  });
  const busy = approve.isPending || reject.isPending;

  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap gap-1">
        {stage.can_act && (
          <>
            <Button
              variant="ghost" className={BTN} disabled={busy} onClick={() => approve.mutate()}
              aria-label={`${stage.is_final ? "Duyệt và phát hành" : "Duyệt"} FAQ #${row.id}`}
            >
              {/* Bước cuối nói rõ hệ quả: đồng ý ở đây là FAQ bắt đầu trả lời người dùng. */}
              {stage.is_final ? "Duyệt & phát hành" : "Duyệt"}
            </Button>
            <Button
              variant="ghost" className={BTN} disabled={busy}
              onClick={() => setReason(reason === null ? "" : null)}
              aria-label={`Từ chối FAQ #${row.id}`}
            >
              Từ chối
            </Button>
          </>
        )}
        {stage.can_edit_here && onEdit && (
          <Button variant="ghost" className={BTN} onClick={() => onEdit(row.id)}>Sửa</Button>
        )}
        {onRequestChanges && (
          <Button
            variant="ghost" className={BTN} onClick={() => onRequestChanges(row)}
            aria-label={`Yêu cầu chỉnh sửa FAQ #${row.id}`}
          >
            Yêu cầu chỉnh sửa
          </Button>
        )}
      </div>

      {/* Lý do từ chối BẮT BUỘC: nút gửi khoá tới khi có chữ, để người duyệt không
          phải nhận 422 sau khi bấm (backend vẫn là chốt thật). */}
      {reason !== null && (
        <div className="flex flex-col gap-1">
          <label htmlFor={`reject-${row.id}`} className="text-xs font-medium text-ink">
            Lý do từ chối <span className="text-status-err">(bắt buộc)</span></label>
          <TextInput
            id={`reject-${row.id}`} value={reason} maxLength={500}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Ví dụ: số ngày phép không khớp văn bản nguồn."
          />
          <div className="flex gap-1">
            <Button className={BTN} disabled={busy || !reason.trim()} onClick={() => reject.mutate()}>
              Gửi từ chối
            </Button>
            <Button variant="ghost" className={BTN} onClick={() => setReason(null)}>Huỷ</Button>
          </div>
        </div>
      )}
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}
    </div>
  );
}

/** Phát hành cả bộ FAQ của một văn bản — chỉ ở bước `per_document`. */
export function DocumentRelease({ stage, documentId, label, count }: {
  stage: KbApprovalStage; documentId: number | null; label: string; count: number;
}) {
  const refresh = useRefreshApproval();
  const [error, setError] = useState("");

  const release = useMutation({
    // Gửi kèm `stage` của ĐÚNG bước màn đang hiện: bỏ trống thì backend tự chọn
    // bước thấp nhất người này được quyết — không phải cái người dùng đang nhìn.
    mutationFn: () => kbFaqApi.approveDocument(documentId as number, { stage: stage.stage_key }),
    onMutate: () => setError(""), onSuccess: refresh,
    onError: (err) => setError(faqErrorMessage(err, "Không phát hành được văn bản này.")),
  });

  return (
    <div className="flex flex-wrap items-center gap-2 border-t border-line-soft bg-card-2 px-4 py-2">
      <span className="text-sm font-medium text-ink">{label}</span>
      <span className="text-xs text-muted">{count} câu đang chờ</span>
      {stage.can_act && documentId != null && (
        <Button
          className="ml-auto px-3 py-1 text-xs" disabled={release.isPending}
          onClick={() => release.mutate()}
          aria-label={`${stage.is_final ? "Phát hành" : "Duyệt"} văn bản ${label}`}
        >
          {stage.is_final ? "Phát hành văn bản" : "Duyệt cả văn bản"}
        </Button>
      )}
      {error && <p className="w-full text-xs text-status-err">{error}</p>}
    </div>
  );
}
