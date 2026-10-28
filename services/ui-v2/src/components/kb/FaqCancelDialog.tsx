/**
 * Huỷ FAQ (spec kb-doc-faq-lifecycle R-7, BR-16) — trạng thái CUỐI, có mã lý do.
 *
 * Mã lấy từ cấu hình (`GET /kb/admin/cancel-reasons`, chỉ mã đang dùng) — FE không tự
 * đánh vần danh sách. `ocr_only` (LOI_OCR) chỉ hiện khi FAQ sinh từ văn bản OCR
 * (`source_kind`); mã `requires_note` (KHAC) bắt buộc ghi chú ≤ 500 ký tự. Nút Huỷ khoá
 * tới khi đủ điều kiện; backend vẫn là chốt thật (422).
 */
import { useId, useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import type { FaqLifecycleState } from "@/lib/kbFaqLabels";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { REASON_MAX, readWriteError, useFaqRefresh } from "@/components/kb/FaqGateFlow";

const FIELD_CLS =
  "mt-1 w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function FaqCancelDialog({ row, code, state, onClose }: {
  row: KbFaq;
  code: string;
  state: FaqLifecycleState | null;
  onClose: () => void;
}) {
  const refresh = useFaqRefresh();
  const selectId = useId();
  const noteId = useId();
  const [reasonCode, setReasonCode] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  const reasons = useQuery({
    queryKey: ["kb", "admin", "cancel-reasons"],
    queryFn: () => kbLifecycleApi.listCancelReasons(),
    staleTime: 60_000,
  });
  const options = useMemo(
    () => (reasons.data?.reasons ?? [])
      .filter((r) => r.status === "active" && (!r.ocr_only || row.source_kind === "OCR"))
      .sort((a, b) => a.ord - b.ord),
    [reasons.data, row.source_kind],
  );
  const picked = options.find((r) => r.code === reasonCode);
  const needsNote = !!picked?.requires_note;
  const ready = !!picked && (!needsNote || !!note.trim());

  const cancel = useMutation({
    mutationFn: () => kbFaqApi.cancelFaq(row.id, {
      reason_code: reasonCode, note: note.trim(), row_version: row.row_version ?? 0,
    }),
    onMutate: () => setError(""),
    onSuccess: () => { refresh(); onClose(); },
    onError: (err) => {
      const failure = readWriteError(err, "Không huỷ được FAQ.");
      if (failure.stale) refresh();
      setError(failure.message);
    },
  });

  return (
    <Modal
      open onClose={onClose} title={`Huỷ ${code}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Quay lại</Button>
          <Button variant="danger" disabled={!ready || cancel.isPending} onClick={() => cancel.mutate()}>
            Huỷ FAQ
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <div className="rounded-xl bg-card-2 p-3">
          <p className="text-xs font-semibold uppercase text-muted">Câu hỏi (bản {row.revision})</p>
          <p className="text-ink">{row.question}</p>
          <p className="mt-2 text-xs font-semibold uppercase text-muted">Câu trả lời</p>
          <p className="text-ink">{row.answer}</p>
        </div>

        {reasons.isLoading && <Spinner label="Đang tải mã lý do…" />}
        {reasons.isError && <ErrorNote message="Không tải được danh sách mã lý do huỷ." />}
        <div>
          <label htmlFor={selectId} className="text-xs font-medium text-ink">
            Mã lý do huỷ <span className="text-status-err">(bắt buộc)</span>
          </label>
          <select id={selectId} className={FIELD_CLS} value={reasonCode}
            onChange={(e) => setReasonCode(e.target.value)}>
            <option value="">— Chọn lý do —</option>
            {options.map((r) => (
              <option key={r.code} value={r.code}>{r.code} · {r.label}</option>
            ))}
          </select>
          {row.source_kind !== "OCR" && (
            <p className="mt-1 text-xs text-muted">Mã lỗi OCR chỉ có với văn bản nguồn OCR.</p>
          )}
        </div>

        {needsNote && (
          <div>
            <label htmlFor={noteId} className="text-xs font-medium text-ink">
              Ghi chú <span className="text-status-err">(bắt buộc)</span>
            </label>
            <textarea id={noteId} className={FIELD_CLS} rows={3} maxLength={REASON_MAX}
              value={note} onChange={(e) => setNote(e.target.value)} />
            <p className="text-xs text-muted">{note.length}/{REASON_MAX}</p>
          </div>
        )}

        <dl className="grid grid-cols-[auto,1fr] gap-x-3 gap-y-1 text-xs">
          <dt className="text-muted">Huỷ ở</dt>
          <dd className="text-ink">
            {state === "pending" ? "Cấp 2 (đang Chờ duyệt)" : "Cấp 1 (đang Mở)"}
          </dd>
        </dl>
        <p className="rounded-xl bg-card-2 px-3 py-2 text-xs text-muted">
          Huỷ là trạng thái cuối, không khôi phục; thông tin huỷ không sửa được sau khi lưu.
        </p>
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
