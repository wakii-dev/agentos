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
import { REASON_MAX, readWriteError, requireFaqRowVersion, useFaqRefresh } from "@/components/kb/FaqGateFlow";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  error: { id: "kb.faq-cancel-dialog.error", defaultMessage: "Không huỷ được FAQ.", description: "Lỗi huỷ FAQ" },
  title: { id: "kb.faq-cancel-dialog.title", defaultMessage: "Huỷ {code}", description: "Tiêu đề hộp thoại huỷ; {code} = mã FAQ" },
  back: { id: "kb.faq-cancel-dialog.back", defaultMessage: "Quay lại", description: "Nút quay lại" },
  submit: { id: "kb.faq-cancel-dialog.submit", defaultMessage: "Huỷ FAQ", description: "Nút xác nhận huỷ FAQ" },
  questionRev: { id: "kb.faq-cancel-dialog.question-rev", defaultMessage: "Câu hỏi (bản {rev})", description: "Nhãn câu hỏi kèm số bản" },
  answer: { id: "kb.faq-cancel-dialog.answer", defaultMessage: "Câu trả lời", description: "Nhãn câu trả lời" },
  loading: { id: "kb.faq-cancel-dialog.loading", defaultMessage: "Đang tải mã lý do…", description: "Spinner" },
  loadError: { id: "kb.faq-cancel-dialog.load-error", defaultMessage: "Không tải được danh sách mã lý do huỷ.", description: "Lỗi tải mã lý do" },
  code: { id: "kb.faq-cancel-dialog.code", defaultMessage: "Mã lý do huỷ", description: "Nhãn ô mã lý do" },
  required: { id: "kb.faq-cancel-dialog.required", defaultMessage: "(bắt buộc)", description: "Đánh dấu bắt buộc" },
  pick: { id: "kb.faq-cancel-dialog.pick", defaultMessage: "— Chọn lý do —", description: "Lựa chọn rỗng" },
  ocrOnly: { id: "kb.faq-cancel-dialog.ocr-only", defaultMessage: "Mã lỗi OCR chỉ có với văn bản nguồn OCR.", description: "Ghi chú mã lỗi OCR" },
  note: { id: "kb.faq-cancel-dialog.note", defaultMessage: "Ghi chú", description: "Nhãn ô ghi chú" },
  at: { id: "kb.faq-cancel-dialog.at", defaultMessage: "Huỷ ở", description: "Nhãn: huỷ ở cấp nào" },
  atLevel2: { id: "kb.faq-cancel-dialog.at-level2", defaultMessage: "Cấp 2 (đang Chờ duyệt)", description: "Huỷ ở cấp 2" },
  atLevel1: { id: "kb.faq-cancel-dialog.at-level1", defaultMessage: "Cấp 1 (đang Mở)", description: "Huỷ ở cấp 1" },
  final: { id: "kb.faq-cancel-dialog.final", defaultMessage: "Huỷ là trạng thái cuối, không khôi phục; thông tin huỷ không sửa được sau khi lưu.", description: "Cảnh báo huỷ là cuối" },
});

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
      reason_code: reasonCode, note: note.trim(), row_version: requireFaqRowVersion(row.row_version),
    }),
    onMutate: () => setError(""),
    onSuccess: () => { refresh(); onClose(); },
    onError: (err) => {
      const failure = readWriteError(err, t(MSG.error));
      if (failure.stale) refresh();
      setError(failure.message);
    },
  });

  return (
    <Modal
      open onClose={onClose} title={t(MSG.title, { code })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.back)}</Button>
          <Button variant="danger" disabled={!ready || cancel.isPending} onClick={() => cancel.mutate()}>
            {t(MSG.submit)}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <div className="rounded-xl bg-card-2 p-3">
          <p className="text-xs font-semibold uppercase text-muted">{t(MSG.questionRev, { rev: row.revision })}</p>
          <p className="text-ink" data-i18n="user-content">{row.question}</p>
          <p className="mt-2 text-xs font-semibold uppercase text-muted">{t(MSG.answer)}</p>
          <p className="text-ink" data-i18n="user-content">{row.answer}</p>
        </div>

        {reasons.isLoading && <Spinner label={t(MSG.loading)} />}
        {reasons.isError && <ErrorNote message={t(MSG.loadError)} />}
        <div>
          <label htmlFor={selectId} className="text-xs font-medium text-ink">
            {t(MSG.code)} <span className="text-status-err">{t(MSG.required)}</span>
          </label>
          <select id={selectId} className={FIELD_CLS} value={reasonCode}
            onChange={(e) => setReasonCode(e.target.value)}>
            <option value="">{t(MSG.pick)}</option>
            {options.map((r) => (
              <option key={r.code} value={r.code} data-i18n="user-content">{r.code} · {r.label}</option>
            ))}
          </select>
          {row.source_kind !== "OCR" && (
            <p className="mt-1 text-xs text-muted">{t(MSG.ocrOnly)}</p>
          )}
        </div>

        {needsNote && (
          <div>
            <label htmlFor={noteId} className="text-xs font-medium text-ink">
              {t(MSG.note)} <span className="text-status-err">{t(MSG.required)}</span>
            </label>
            <textarea id={noteId} className={FIELD_CLS} rows={3} maxLength={REASON_MAX}
              value={note} onChange={(e) => setNote(e.target.value)} />
            <p className="text-xs text-muted">{note.length}/{REASON_MAX}</p>
          </div>
        )}

        <dl className="grid grid-cols-[auto,1fr] gap-x-3 gap-y-1 text-xs">
          <dt className="text-muted">{t(MSG.at)}</dt>
          <dd className="text-ink">
            {state === "pending" ? t(MSG.atLevel2) : t(MSG.atLevel1)}
          </dd>
        </dl>
        <p className="rounded-xl bg-card-2 px-3 py-2 text-xs text-muted">
          {t(MSG.final)}
        </p>
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
