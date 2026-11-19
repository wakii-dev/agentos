/**
 * 👍/👎 cho một câu trả lời (R-9 / #5). Chỉ hiện khi câu trả lời đã có id trong DB
 * — `done.data.message_id` mang id đó ngay khi lượt kết thúc (T-23).
 *
 * 👎 **BẮT BUỘC chọn 1 lý do nhanh** + ghi chú tuỳ chọn: backend trả **422**
 * (`fields.reason` + `message_vi`) nếu thiếu, vì một "chưa hữu ích" không nói vì
 * sao thì màn quản trị không làm được gì với nó. Nút Gửi vì thế bị khoá tới khi có
 * lý do — chặn ở đây để người dùng không phải nhận lỗi sau khi bấm.
 *
 * 👍 gửi ngay, không hỏi gì (lý do là tuỳ chọn ở backend và không cần thiết ở đây).
 */
import { useEffect, useState } from "react";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { cn } from "@/lib/format";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { CONVERSATION_KEY_ROOT } from "@/components/kb/useKbChat";
import { FEEDBACK_REASONS } from "@/lib/kbFeedbackTypes";
import type { KbFeedbackReason } from "@/lib/kbTypes";
import { Button, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  sendError: { id: "kb.feedback-buttons.send-error", defaultMessage: "Không gửi được đánh giá — vui lòng thử lại.", description: "Lỗi gửi đánh giá" },
  helpful: { id: "kb.feedback-buttons.helpful", defaultMessage: "Câu trả lời có hữu ích không?", description: "Câu hỏi đánh giá" },
  up: { id: "kb.feedback-buttons.up", defaultMessage: "Hữu ích", description: "Nút 👍" },
  down: { id: "kb.feedback-buttons.down", defaultMessage: "Chưa hữu ích", description: "Nút 👎" },
  thanks: { id: "kb.feedback-buttons.thanks", defaultMessage: "Đã ghi nhận, cảm ơn bạn.", description: "Cảm ơn sau đánh giá" },
  where: { id: "kb.feedback-buttons.where", defaultMessage: "Chưa đúng ở đâu?", description: "Tiêu đề chọn lý do" },
  pickOne: { id: "kb.feedback-buttons.pick-one", defaultMessage: "(chọn 1 lý do)", description: "Ghi chú" },
  note: { id: "kb.feedback-buttons.note", defaultMessage: "Ghi chú thêm (không bắt buộc)", description: "Nhãn ô ghi chú" },
  notePh: { id: "kb.feedback-buttons.note-ph", defaultMessage: "Ví dụ: trích dẫn sai điều khoản", description: "Placeholder" },
  submit: { id: "kb.feedback-buttons.submit", defaultMessage: "Gửi đánh giá", description: "Nút gửi" },
  skip: { id: "kb.feedback-buttons.skip", defaultMessage: "Bỏ qua", description: "Nút bỏ qua" },
  pickHint: { id: "kb.feedback-buttons.pick-hint", defaultMessage: "Chọn một lý do để Tím biết cần sửa gì.", description: "Gợi ý" },
});

export function FeedbackButtons({
  messageId, value,
}: { messageId: string; value: number | null }) {
  const [pending, setPending] = useState<1 | -1 | null>(null);
  const [reason, setReason] = useState<KbFeedbackReason | null>(null);
  const [note, setNote] = useState("");
  const [sent, setSent] = useState<number | null>(value);
  const [error, setError] = useState("");
  const qc = useQueryClient();
  // The server's vote is the source of truth (#2300): the bubble of a turn that just ended is
  // replaced by its transcript row, which mounts with the `feedback` of the transcript read
  // before the click — so a vote must reach the transcript, and a newer value from it wins.
  useEffect(() => {
    if (value !== null) setSent(value);
  }, [value]);

  const mutation = useMutation({
    mutationFn: (vars: { v: 1 | -1; reason: KbFeedbackReason | null; note: string }) =>
      kbApi.sendFeedback(messageId, vars.v, { reason: vars.reason, note: vars.note }),
    onMutate: () => setError(""),
    onSuccess: (_data, vars) => {
      setSent(vars.v);
      // option-level onSuccess: still runs when the live bubble unmounted while the POST was in flight
      void qc.invalidateQueries({ queryKey: CONVERSATION_KEY_ROOT });
      setPending(null);
      setReason(null);
      setNote("");
    },
    onError: (err) =>
      setError(faqErrorMessage(err, t(MSG.sendError))),
  });

  const vote = (v: 1 | -1) => {
    setError("");
    if (v === -1) {
      // Mở khung chọn lý do; chưa gửi gì cả (R-9: 👎 không có lý do là 422).
      setPending(-1);
      return;
    }
    mutation.mutate({ v, reason: null, note: "" });
  };

  const noteId = `kb-feedback-note-${messageId}`;
  const reasonGroupId = `kb-feedback-reason-${messageId}`;

  return (
    <div className="mt-3 flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <span className="text-xs text-muted">{t(MSG.helpful)}</span>
        <button
          type="button"
          aria-label={t(MSG.up)}
          aria-pressed={sent === 1}
          onClick={() => vote(1)}
          disabled={mutation.isPending}
          className={cn(
            "rounded-lg p-1.5 transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
            sent === 1 ? "bg-status-ok-bg text-status-ok" : "text-muted hover:bg-card-2 hover:text-ink",
          )}
        >
          <ThumbsUp className="h-4 w-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          aria-label={t(MSG.down)}
          aria-pressed={sent === -1}
          onClick={() => vote(-1)}
          disabled={mutation.isPending}
          className={cn(
            "rounded-lg p-1.5 transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
            sent === -1 ? "bg-status-err-bg text-status-err" : "text-muted hover:bg-card-2 hover:text-ink",
          )}
        >
          <ThumbsDown className="h-4 w-4" aria-hidden="true" />
        </button>
        {sent != null && pending == null && <span className="text-xs text-muted">{t(MSG.thanks)}</span>}
      </div>

      {pending === -1 && (
        <div className="flex flex-col gap-3 rounded-xl bg-card-2 p-3">
          <fieldset>
            <legend id={reasonGroupId} className="text-xs font-medium text-ink">
              {t(MSG.where)} <span className="text-status-err">{t(MSG.pickOne)}</span>
            </legend>
            <div className="mt-2 flex flex-wrap gap-1.5" role="radiogroup" aria-labelledby={reasonGroupId}>
              {FEEDBACK_REASONS.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  role="radio"
                  aria-checked={reason === r.id}
                  onClick={() => setReason(r.id)}
                  className={cn(
                    "rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                    reason === r.id
                      ? "bg-status-err-bg text-status-err"
                      : "bg-card text-muted hover:text-ink",
                  )}
                >
                  {r.label}
                </button>
              ))}
            </div>
          </fieldset>

          <div>
            <label htmlFor={noteId} className="text-xs font-medium text-ink">
              {t(MSG.note)}
            </label>
            <TextInput
              id={noteId}
              className="mt-1 w-full"
              value={note}
              maxLength={1000}
              onChange={(e) => setNote(e.target.value)}
              placeholder={t(MSG.notePh)}
            />
          </div>

          <div className="flex gap-2">
            <Button
              type="button"
              onClick={() => mutation.mutate({ v: -1, reason, note })}
              disabled={mutation.isPending || !reason}
            >
              {/* "Gửi đánh giá", không phải "Gửi": ô soạn câu hỏi ngay bên dưới cũng
                  có nút Gửi — hai nút cùng tên trên một màn là bẫy cho cả người dùng
                  và trình đọc màn hình. */}
              {t(MSG.submit)}
            </Button>
            <Button
              type="button"
              variant="ghost"
              onClick={() => {
                setPending(null);
                setReason(null);
                setError("");
              }}
            >
              {t(MSG.skip)}
            </Button>
          </div>
          {!reason && (
            <p className="text-xs text-muted">{t(MSG.pickHint)}</p>
          )}
        </div>
      )}
      {error && <p className="text-xs text-status-err">{error}</p>}
    </div>
  );
}
