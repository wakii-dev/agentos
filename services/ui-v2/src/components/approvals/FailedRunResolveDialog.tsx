/**
 * Hộp «Đã xử lý tay» (spec approvals-rejected-block-failed-runs R-5e): ghi chú BẮT BUỘC (1–500 ký tự
 * sau trim) rồi `POST /approvals/failed-runs/{id}/resolve`. Dòng chuyển `resolved_manual` + người/lúc/
 * ghi chú ở DB và ẩn khỏi tab. Lỗi của lần gửi hiện ngay trong hộp (chỗ người dùng vừa bấm).
 *
 * Dùng lại `components/sessions/Modal` (focus-trap + Esc + aria-modal).
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Modal } from "@/components/sessions/Modal";
import { Button, ErrorNote, RequiredMark } from "@/components/ui";
import { FAILED_MSG, actionErrorMessage } from "@/components/approvals/FailedRunsPanel.messages";
import { ApiError } from "@/lib/http";
import { t } from "@/lib/i18n";
import {
  FAILED_RUNS_KEY, FAILED_RUN_NOTE_MAX, failedRunsApi, type FailedRunItem,
} from "@/lib/failedRunsApi";

const NOTE_ID = "failed-run-resolve-note";

export function FailedRunResolveDialog({ item, onClose, onResolved }: {
  item: FailedRunItem;
  onClose: () => void;
  onResolved: (item: FailedRunItem) => void;
}) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const [showError, setShowError] = useState(false);
  const [error, setError] = useState("");

  const mutation = useMutation({
    mutationFn: (text: string) => failedRunsApi.resolve(item.id, text),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: FAILED_RUNS_KEY });
      onResolved(item);
    },
    onError: (err) => {
      setError(actionErrorMessage(err));
      // 409/404: dòng không còn mở ⇒ đọc lại danh sách để nó nói đúng.
      if (err instanceof ApiError && (err.status === 409 || err.status === 404)) {
        void queryClient.invalidateQueries({ queryKey: FAILED_RUNS_KEY });
      }
    },
  });

  const empty = note.trim() === "";
  const submit = () => {
    if (mutation.isPending) return;
    setShowError(empty);
    if (empty) return;
    setError("");
    mutation.mutate(note.trim());
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={t(FAILED_MSG.resolveTitle, { key: item.item_key })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={mutation.isPending}>{t(FAILED_MSG.cancel)}</Button>
          <Button onClick={submit} disabled={mutation.isPending}>
            {mutation.isPending ? t(FAILED_MSG.saving) : t(FAILED_MSG.resolveConfirm)}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <p className="text-sm leading-6 text-muted">{t(FAILED_MSG.resolveIntro)}</p>
        <label htmlFor={NOTE_ID} className="text-sm font-medium text-ink">
          {t(FAILED_MSG.noteLabel)}<RequiredMark />
        </label>
        <textarea
          id={NOTE_ID}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          maxLength={FAILED_RUN_NOTE_MAX}
          rows={4}
          aria-invalid={showError && empty}
          aria-describedby={showError && empty ? `${NOTE_ID}-error` : undefined}
          className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
        />
        {showError && empty && (
          <p id={`${NOTE_ID}-error`} className="text-xs text-status-err" role="alert">
            {t(FAILED_MSG.noteRequired, { max: FAILED_RUN_NOTE_MAX })}
          </p>
        )}
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
