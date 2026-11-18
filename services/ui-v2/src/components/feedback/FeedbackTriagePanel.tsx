/**
 * Khối "Xử lý (team AI)" trong chi tiết báo cáo (spec platform-feedback R-28): đổi trạng thái theo bảng chuyển
 * của SERVER (`GET /feedback/settings` → `transitions`, không chép bảng thứ hai ở FE), lời nhắn công khai tuỳ
 * chọn và mã việc (Jira/GitLab → `jira_key`). Gửi `PATCH /feedback/{id}` — chỉ các khoá đã đổi. Chỉ hiện cho
 * người có `feedback.triage` (Modal quyết định); backend vẫn là cổng thật (403 với người khác).
 */
import { useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote } from "@/components/ui";
import { enumLabel } from "@/lib/enumLabel";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { feedbackApi } from "@/lib/feedbackApi";
import type { Feedback, FeedbackStatus, FeedbackTriagePatch } from "@/lib/feedbackTypes";
import { STATUS_LABELS } from "@/components/feedback/feedbackMessages";
import { SELECT_CLS } from "@/components/feedback/FeedbackFilters";
import { FEEDBACK_KEYS } from "@/components/feedback/useFeedbackSettings";

const MSG = defineMessages({
  heading: { id: "feedback.triage.heading", defaultMessage: "Xử lý (team AI)", description: "Tiêu đề khối đổi trạng thái trong chi tiết báo cáo (chỉ team AI thấy)" },
  status: { id: "feedback.triage.status", defaultMessage: "Chuyển trạng thái", description: "Nhãn ô chọn trạng thái kế tiếp" },
  keep: { id: "feedback.triage.keep", defaultMessage: "Giữ nguyên ({current})", description: "Lựa chọn không đổi trạng thái; {current} = trạng thái hiện tại" },
  noMove: { id: "feedback.triage.no-move", defaultMessage: "Trạng thái này không chuyển tiếp được.", description: "Khi trạng thái hiện tại không có bước kế tiếp" },
  message: { id: "feedback.triage.message", defaultMessage: "Lời nhắn cho người báo (tuỳ chọn)", description: "Nhãn ô lời nhắn công khai gửi kèm khi cập nhật" },
  messageHint: { id: "feedback.triage.message-hint", defaultMessage: "Người báo thấy lời nhắn này trên dòng thời gian. Tối đa {max} ký tự.", description: "Gợi ý ô lời nhắn" },
  workKey: { id: "feedback.triage.work-key", defaultMessage: "Mã việc (Jira / GitLab)", description: "Nhãn ô mã việc liên kết, vd TADS-123 hoặc #2196" },
  submit: { id: "feedback.triage.submit", defaultMessage: "Cập nhật", description: "Nút lưu thay đổi xử lý" },
  submitting: { id: "feedback.triage.submitting", defaultMessage: "Đang cập nhật…", description: "Nút Cập nhật khi đang gửi" },
  saved: { id: "feedback.triage.saved", defaultMessage: "Đã cập nhật báo cáo.", description: "Thông báo cập nhật thành công" },
  closedHint: { id: "feedback.triage.closed-hint", defaultMessage: "Báo cáo đã đóng — chọn \"Đang xem xét\" để mở lại thì mới gửi lời nhắn được.", description: "Gợi ý khi báo cáo đóng: lời nhắn chỉ đi kèm việc mở lại" },
  error: { id: "feedback.triage.error", defaultMessage: "Không cập nhật được — vui lòng thử lại.", description: "Lỗi chung khi cập nhật" },
});

/** Chỉ khoá đã đổi (server áp đúng các khoá gửi lên; `jira_key` rỗng ⇒ `null` = xoá). */
export function buildTriagePatch(fb: Feedback, next: { status: FeedbackStatus | ""; reply: string; workKey: string }): FeedbackTriagePatch {
  const patch: FeedbackTriagePatch = {};
  if (next.status) patch.status = next.status;
  const reply = next.reply.trim();
  if (reply) patch.reply = reply;
  const key = next.workKey.trim();
  if (key !== (fb.jira_key ?? "")) patch.jira_key = key || null;
  return patch;
}

export function FeedbackTriagePanel({ feedback, transitions, maxReply }: {
  feedback: Feedback;
  transitions: Partial<Record<FeedbackStatus, FeedbackStatus[]>>;
  maxReply: number;
}) {
  const id = useId();
  const queryClient = useQueryClient();
  const next = transitions[feedback.status] ?? [];
  const [status, setStatus] = useState<FeedbackStatus | "">("");
  const [reply, setReply] = useState("");
  const [workKey, setWorkKey] = useState(feedback.jira_key ?? "");
  // Đóng ⇒ server chỉ nhận lời nhắn khi CÙNG lượt mở lại (store._ensure_open) — khoá ô cho khớp.
  const messageLocked = feedback.status === "closed" && status === "";
  const patch = buildTriagePatch(feedback, { status, reply: messageLocked ? "" : reply, workKey });
  const save = useMutation({
    mutationFn: () => feedbackApi.update(feedback.feedback_id, patch),
    onSuccess: () => {
      setStatus("");
      setReply("");
      void queryClient.invalidateQueries({ queryKey: FEEDBACK_KEYS.all });
    },
  });
  const blocked = Object.keys(patch).length === 0 || save.isPending;
  const current = enumLabel(STATUS_LABELS, feedback.status, "feedback.status");

  return (
    <section aria-labelledby={`${id}-heading`} className="flex flex-col gap-3 rounded-2xl border border-line bg-card-2 p-4">
      <h3 id={`${id}-heading`} className="text-sm font-semibold text-ink">{t(MSG.heading)}</h3>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (!blocked) save.mutate();
        }}
      >
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex flex-col gap-1">
            <label htmlFor={`${id}-status`} className="text-xs font-medium text-ink">{t(MSG.status)}</label>
            <select
              id={`${id}-status`} className={SELECT_CLS} value={status} disabled={next.length === 0}
              onChange={(e) => setStatus(e.target.value as FeedbackStatus | "")}
            >
              <option value="">{t(MSG.keep, { current })}</option>
              {next.map((s) => <option key={s} value={s}>{enumLabel(STATUS_LABELS, s, "feedback.status")}</option>)}
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor={`${id}-key`} className="text-xs font-medium text-ink">{t(MSG.workKey)}</label>
            <input
              id={`${id}-key`} className={SELECT_CLS} value={workKey}
              onChange={(e) => setWorkKey(e.target.value)}
            />
          </div>
        </div>
        {next.length === 0 && <p className="text-xs text-muted">{t(MSG.noMove)}</p>}
        <div className="flex flex-col gap-1.5">
          <label htmlFor={`${id}-reply`} className="text-xs font-medium text-ink">{t(MSG.message)}</label>
          <textarea
            id={`${id}-reply`} rows={2} maxLength={maxReply} value={reply} aria-describedby={`${id}-hint`}
            disabled={messageLocked}
            onChange={(e) => setReply(e.target.value)}
            className="w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          />
          <p id={`${id}-hint`} className="text-xs text-muted">
            {messageLocked ? t(MSG.closedHint) : t(MSG.messageHint, { max: maxReply })}
          </p>
        </div>
        {save.isError && <ErrorNote message={formatApiError(save.error, t(MSG.error))} />}
        {save.isSuccess && <p className="text-sm text-status-ok" role="status">{t(MSG.saved)}</p>}
        <div className="flex justify-end">
          <Button type="submit" disabled={blocked}>{save.isPending ? t(MSG.submitting) : t(MSG.submit)}</Button>
        </div>
      </form>
    </section>
  );
}
