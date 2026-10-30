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

const KIND_HINT: Record<KbRegressionExpectedKind, string> = {
  answer_from_document: "Tím phải trả lời, có trích dẫn (văn bản dưới đây nếu chọn).",
  ask_back: "Tím phải hỏi lại để làm rõ câu hỏi.",
  refuse_correctly: "Kho không có căn cứ — Tím phải từ chối.",
};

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
    onError: (err) => setError(learningErrorMessage(err, "Không lưu được ca kiểm.")),
  });

  const question = target.mode === "create" ? target.question : target.case.question_redacted;
  const title = target.mode === "create" ? "Đánh dấu ca kiểm" : `Sửa kỳ vọng ca #${target.case.id}`;

  return (
    <Modal
      open onClose={onClose} title={title}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Quay lại</Button>
          <Button disabled={save.isPending} onClick={() => save.mutate()}>
            {target.mode === "create" ? "Lưu ca kiểm" : "Lưu kỳ vọng"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4 text-sm">
        <p className="rounded-xl bg-card-2 px-3 py-2 text-ink">{question}</p>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-xs font-medium text-ink">Kỳ vọng khi chạy lại</legend>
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
              value={docId} onChange={setDocId} label="Văn bản kỳ vọng (tuỳ chọn)"
              hint="Bỏ trống = chỉ cần Tím trả lời có trích dẫn, văn bản nào cũng được."
            />
          ) : (
            <div className="flex items-center gap-2 rounded-xl border border-line bg-card-2 px-3 py-2">
              <span className="min-w-0 flex-1 truncate text-ink">
                {current?.expected_document_title || "Văn bản"} <span className="text-muted">· #{docId}</span>
              </span>
              <Button variant="ghost" className="px-2 py-1 text-xs" onClick={() => { setDocId(""); setRepick(true); }}>
                Chọn văn bản khác
              </Button>
            </div>
          )
        )}
        <p className="text-xs text-muted">
          Ca kiểm được chạy lại hằng đêm qua đúng cửa hỏi đáp của nhân viên và so với lần trước.
        </p>
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
