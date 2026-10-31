/**
 * "Đánh dấu ca kiểm" (spec kb-learning-loop R-3, OQ-1) — biến một câu chưa trả lời thành ca
 * hồi quy kèm KỲ VỌNG: trả lời từ văn bản X · hỏi lại · từ chối đúng. Cùng form dùng để SỬA kỳ
 * vọng của một ca đang có (PATCH). Câu hỏi không sửa được (backend lưu bản đã che lại, OQ-2).
 * Văn bản kỳ vọng là tuỳ chọn và chỉ áp cho "trả lời từ văn bản" (backend 422 nếu khác).
 */
import { useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { kbLearningApi } from "@/lib/kbLearningApi";
import {
  REGRESSION_EXPECTED_KINDS, type KbRegressionCase, type KbRegressionExpectedKind,
} from "@/lib/kbLearningTypes";
import { EXPECTED_KIND_LABELS, learningErrorMessage } from "@/lib/kbLearningLabels";
import { Button, ErrorNote } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { DocumentPicker } from "@/components/kb/DocumentPicker";
import { translatedTable } from "@/lib/kbI18n";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  hintAnswerFromDocument: { id: "kb.regression-case-dialog.hint-answer-from-document", defaultMessage: "Tím phải trả lời, có trích dẫn (văn bản dưới đây nếu chọn).", description: "Giải thích kết cục kỳ vọng `answer_from_document`" },
  hintAskBack: { id: "kb.regression-case-dialog.hint-ask-back", defaultMessage: "Tím phải hỏi lại để làm rõ câu hỏi.", description: "Giải thích kết cục kỳ vọng `ask_back`" },
  hintRefuseCorrectly: { id: "kb.regression-case-dialog.hint-refuse-correctly", defaultMessage: "Kho không có căn cứ — Tím phải từ chối.", description: "Giải thích kết cục kỳ vọng `refuse_correctly`" },
  saveError: { id: "kb.regression-case-dialog.save-error", defaultMessage: "Không lưu được ca kiểm.", description: "Lỗi" },
  createTitle: { id: "kb.regression-case-dialog.create-title", defaultMessage: "Đánh dấu ca kiểm", description: "Tiêu đề" },
  editTitle: { id: "kb.regression-case-dialog.edit-title", defaultMessage: "Sửa kỳ vọng ca #{id}", description: "Tiêu đề" },
  back: { id: "kb.regression-case-dialog.back", defaultMessage: "Quay lại", description: "Nút" },
  saveCase: { id: "kb.regression-case-dialog.save-case", defaultMessage: "Lưu ca kiểm", description: "Nút" },
  saveExpected: { id: "kb.regression-case-dialog.save-expected", defaultMessage: "Lưu kỳ vọng", description: "Nút" },
  legend: { id: "kb.regression-case-dialog.legend", defaultMessage: "Kỳ vọng khi chạy lại", description: "Tiêu đề nhóm" },
  doc: { id: "kb.regression-case-dialog.doc", defaultMessage: "Văn bản kỳ vọng (tuỳ chọn)", description: "Nhãn" },
  docHint: { id: "kb.regression-case-dialog.doc-hint", defaultMessage: "Bỏ trống = chỉ cần Tím trả lời có trích dẫn, văn bản nào cũng được.", description: "Gợi ý" },
  docDefault: { id: "kb.regression-case-dialog.doc-default", defaultMessage: "Văn bản", description: "Tên mặc định" },
  repick: { id: "kb.regression-case-dialog.repick", defaultMessage: "Chọn văn bản khác", description: "Nút" },
  note: { id: "kb.regression-case-dialog.note", defaultMessage: "Ca kiểm được chạy lại hằng đêm qua đúng cửa hỏi đáp của nhân viên và so với lần trước.", description: "Ghi chú" },
});

const KIND_HINT: Record<KbRegressionExpectedKind, string> = translatedTable({
  answer_from_document: MSG.hintAnswerFromDocument,
  ask_back: MSG.hintAskBack,
  refuse_correctly: MSG.hintRefuseCorrectly,
});

export type RegressionCaseTarget =
  | { mode: "create"; unansweredId: number; question: string }
  | { mode: "edit"; case: KbRegressionCase };

export function RegressionCaseDialog({ target, onClose, onSaved }: {
  target: RegressionCaseTarget;
  onClose: () => void;
  onSaved?: (c: KbRegressionCase) => void;
}) {
  const qc = useQueryClient();
  const ids = useId();
  const current = target.mode === "edit" ? target.case : null;
  const [kind, setKind] = useState<KbRegressionExpectedKind>(current?.expected_kind ?? "answer_from_document");
  const [docId, setDocId] = useState(current?.expected_document_id ? String(current.expected_document_id) : "");
  const [repick, setRepick] = useState(!current?.expected_document_id);
  const [error, setError] = useState("");

  const save = useMutation({
    mutationFn: () => {
      const exp = { expected_kind: kind, expected_document_id: docId ? Number(docId) : null };
      return target.mode === "create"
        ? kbLearningApi.markCase(target.unansweredId, exp)
        : kbLearningApi.updateCase(target.case.id, exp);
    },
    onMutate: () => setError(""),
    onSuccess: (out) => {
      void qc.invalidateQueries({ queryKey: ["kb", "regression", "cases"] });
      onSaved?.(out.case);
      onClose();
    },
    onError: (err) => setError(learningErrorMessage(err, t(MSG.saveError))),
  });

  const question = target.mode === "create" ? target.question : target.case.question_redacted;
  const title = target.mode === "create" ? t(MSG.createTitle) : t(MSG.editTitle, { id: target.case.id });

  return (
    <Modal
      open onClose={onClose} title={title}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.back)}</Button>
          <Button disabled={save.isPending} onClick={() => save.mutate()}>
            {target.mode === "create" ? t(MSG.saveCase) : t(MSG.saveExpected)}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4 text-sm">
        <p className="rounded-xl bg-card-2 px-3 py-2 text-ink" data-i18n="user-content">{question}</p>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-xs font-medium text-ink">{t(MSG.legend)}</legend>
          {REGRESSION_EXPECTED_KINDS.map((k) => (
            <label key={k} htmlFor={`${ids}-${k}`} className="flex items-start gap-2">
              <input
                id={`${ids}-${k}`} type="radio" name={`${ids}-kind`} value={k}
                checked={kind === k} onChange={() => setKind(k)} className="mt-1 h-4 w-4 accent-accent"
              />
              <span>
                <span className="font-medium text-ink">{EXPECTED_KIND_LABELS[k]}</span>
                <span className="block text-xs text-muted">{KIND_HINT[k]}</span>
              </span>
            </label>
          ))}
        </fieldset>
        {kind === "answer_from_document" && (
          repick ? (
            <DocumentPicker
              value={docId} onChange={setDocId} label={t(MSG.doc)}
              hint={t(MSG.docHint)}
            />
          ) : (
            <div className="flex items-center gap-2 rounded-xl border border-line bg-card-2 px-3 py-2">
              <span className="min-w-0 flex-1 truncate text-ink">
                {current?.expected_document_title || t(MSG.docDefault)} <span className="text-muted">· #{docId}</span>
              </span>
              <Button variant="ghost" className="px-2 py-1 text-xs" onClick={() => { setDocId(""); setRepick(true); }}>
                {t(MSG.repick)}
              </Button>
            </div>
          )
        )}
        <p className="text-xs text-muted">
          {t(MSG.note)}
        </p>
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
