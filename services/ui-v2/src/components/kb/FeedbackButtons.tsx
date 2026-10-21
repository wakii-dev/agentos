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
import { useState } from "react";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useMutation } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { cn } from "@/lib/format";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { FEEDBACK_REASONS } from "@/lib/kbFeedbackTypes";
import type { KbFeedbackReason } from "@/lib/kbTypes";
import { Button, TextInput } from "@/components/ui";

export function FeedbackButtons({
  messageId, value,
}: { messageId: string; value: number | null }) {
  const [pending, setPending] = useState<1 | -1 | null>(null);
  const [reason, setReason] = useState<KbFeedbackReason | null>(null);
  const [note, setNote] = useState("");
  const [sent, setSent] = useState<number | null>(value);
  const [error, setError] = useState("");

  const mutation = useMutation({
    mutationFn: (vars: { v: 1 | -1; reason: KbFeedbackReason | null; note: string }) =>
      kbApi.sendFeedback(messageId, vars.v, { reason: vars.reason, note: vars.note }),
    onMutate: () => setError(""),
    onSuccess: (_data, vars) => {
      setSent(vars.v);
      setPending(null);
      setReason(null);
      setNote("");
    },
    onError: (err) =>
      setError(faqErrorMessage(err, "Không gửi được đánh giá — vui lòng thử lại.")),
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
        <span className="text-xs text-muted">Câu trả lời có hữu ích không?</span>
        <button
          type="button"
          aria-label="Hữu ích"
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
          aria-label="Chưa hữu ích"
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
        {sent != null && pending == null && <span className="text-xs text-muted">Đã ghi nhận, cảm ơn bạn.</span>}
      </div>

      {pending === -1 && (
        <div className="flex flex-col gap-3 rounded-xl bg-card-2 p-3">
          <fieldset>
            <legend id={reasonGroupId} className="text-xs font-medium text-ink">
              Chưa đúng ở đâu? <span className="text-status-err">(chọn 1 lý do)</span>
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
              Ghi chú thêm (không bắt buộc)
            </label>
            <TextInput
              id={noteId}
              className="mt-1 w-full"
              value={note}
              maxLength={1000}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Ví dụ: trích dẫn sai điều khoản"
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
              Gửi đánh giá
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
              Bỏ qua
            </Button>
          </div>
          {!reason && (
            <p className="text-xs text-muted">Chọn một lý do để Tím biết cần sửa gì.</p>
          )}
        </div>
      )}
      {error && <p className="text-xs text-status-err">{error}</p>}
    </div>
  );
}
