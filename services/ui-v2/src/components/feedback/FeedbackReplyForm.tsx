/**
 * Form trả lời của người báo (spec platform-feedback R-10): nội dung bắt buộc + tệp tuỳ chọn (cùng giới
 * hạn R-5). Trả lời lúc "Cần thêm thông tin" ⇒ server tự chuyển về "Đang xem xét". Báo cáo đã đóng ⇒ không
 * hiện form (server cũng trả 409).
 */
import { useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { buildReplyForm, feedbackApi } from "@/lib/feedbackApi";
import type { FeedbackLimits } from "@/lib/feedbackTypes";
import { checkFiles, fileProblemMessage } from "@/components/feedback/feedbackFiles";
import { FeedbackAttachments } from "@/components/feedback/FeedbackAttachments";
import { FEEDBACK_KEYS } from "@/components/feedback/useFeedbackSettings";

const MSG = defineMessages({
  label: { id: "feedback.reply.label", defaultMessage: "Trả lời team AI", description: "Nhãn ô trả lời trong chi tiết báo cáo (người báo)" },
  labelOther: { id: "feedback.reply.label-other", defaultMessage: "Trả lời", description: "Nhãn ô trả lời khi người xem không phải người báo (team AI, lead mảng — R-27)" },
  needInfo: { id: "feedback.reply.need-info", defaultMessage: "Team AI cần thêm thông tin — hãy trả lời bên dưới.", description: "Gợi ý khi trạng thái là Cần thêm thông tin" },
  hint: { id: "feedback.reply.hint", defaultMessage: "Tối đa {max} ký tự.", description: "Gợi ý độ dài trả lời" },
  submit: { id: "feedback.reply.submit", defaultMessage: "Gửi trả lời", description: "Nút gửi trả lời" },
  submitting: { id: "feedback.reply.submitting", defaultMessage: "Đang gửi…", description: "Nút gửi trả lời khi đang gửi" },
  error: { id: "feedback.reply.error", defaultMessage: "Không gửi được trả lời — vui lòng thử lại.", description: "Lỗi chung khi gửi trả lời" },
  sent: { id: "feedback.reply.sent", defaultMessage: "Đã gửi trả lời.", description: "Thông báo gửi trả lời thành công" },
});

export function FeedbackReplyForm({
  feedbackId, limits, needInfo, asReporter = true,
}: { feedbackId: string; limits: FeedbackLimits; needInfo: boolean; asReporter?: boolean }) {
  const id = useId();
  const queryClient = useQueryClient();
  const [body, setBody] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const send = useMutation({
    mutationFn: () => feedbackApi.reply(feedbackId, buildReplyForm(body.trim(), files)),
    onSuccess: () => {
      setBody("");
      setFiles([]);
      setProblem(null);
      void queryClient.invalidateQueries({ queryKey: FEEDBACK_KEYS.detail(feedbackId) });
      void queryClient.invalidateQueries({ queryKey: FEEDBACK_KEYS.mine });
    },
  });

  const addFiles = (incoming: File[]) => {
    const next = [...files, ...incoming];
    const found = checkFiles(next, limits);
    if (found) {
      setProblem(fileProblemMessage(found));
      return;
    }
    setProblem(null);
    setFiles(next);
  };

  const blocked = body.trim() === "" || send.isPending;
  const maxReply = limits.max_reply; // từ GET /feedback/settings như mọi giới hạn khác

  return (
    <form
      className="flex flex-col gap-3 border-t border-line pt-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!blocked) send.mutate();
      }}
    >
      {needInfo && <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-sm text-status-warn">{t(MSG.needInfo)}</p>}
      <div className="flex flex-col gap-1.5">
        <label htmlFor={`${id}-body`} className="text-sm font-medium text-ink">{t(asReporter ? MSG.label : MSG.labelOther)}</label>
        <textarea
          id={`${id}-body`} rows={3} maxLength={maxReply} value={body} required
          aria-describedby={`${id}-hint`}
          onChange={(e) => setBody(e.target.value)}
          className="w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
        />
        <p id={`${id}-hint`} className="text-xs text-muted">{t(MSG.hint, { max: maxReply })}</p>
      </div>
      <FeedbackAttachments
        idPrefix={`${id}-reply`} files={files} limits={limits} problem={problem}
        onAddFiles={addFiles} onRemove={(index) => setFiles(files.filter((_, i) => i !== index))}
        disabled={send.isPending}
      />
      {send.isError && <ErrorNote message={formatApiError(send.error, t(MSG.error))} />}
      {send.isSuccess && <p className="text-sm text-status-ok" role="status">{t(MSG.sent)}</p>}
      <div className="flex justify-end">
        <Button type="submit" disabled={blocked}>{send.isPending ? t(MSG.submitting) : t(MSG.submit)}</Button>
      </div>
    </form>
  );
}
