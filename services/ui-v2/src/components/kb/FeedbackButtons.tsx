/**
 * 👍/👎 + lý do cho một câu trả lời (R-09). Chỉ hiện khi câu trả lời đã có id
 * trong DB — `done.data.message_id` mang id đó ngay khi lượt kết thúc (T-23), nên
 * đánh giá được luôn, không cần nạp lại transcript.
 */
import { useState } from "react";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useMutation } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { cn } from "@/lib/format";
import { Button, TextInput } from "@/components/ui";

export function FeedbackButtons({
  messageId, value,
}: { messageId: string; value: number | null }) {
  const [pending, setPending] = useState<1 | -1 | null>(null);
  const [note, setNote] = useState("");
  const [sent, setSent] = useState<number | null>(value);

  const mutation = useMutation({
    mutationFn: (vars: { v: 1 | -1; note: string }) => kbApi.sendFeedback(messageId, vars.v, vars.note),
    onSuccess: (_data, vars) => {
      setSent(vars.v);
      setPending(null);
      setNote("");
    },
  });

  const vote = (v: 1 | -1) => {
    if (v === -1) {
      setPending(-1);
      return;
    }
    mutation.mutate({ v, note: "" });
  };

  const noteId = `kb-feedback-note-${messageId}`;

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
        <div className="flex flex-col gap-2 rounded-xl bg-card-2 p-3 sm:flex-row sm:items-end">
          <div className="flex-1">
            <label htmlFor={noteId} className="text-xs font-medium text-ink">
              Chưa đúng ở đâu? (không bắt buộc)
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
            <Button type="button" onClick={() => mutation.mutate({ v: -1, note })} disabled={mutation.isPending}>
              Gửi
            </Button>
            <Button type="button" variant="ghost" onClick={() => setPending(null)}>
              Bỏ qua
            </Button>
          </div>
        </div>
      )}
      {mutation.isError && <p className="text-xs text-status-err">Không gửi được đánh giá — vui lòng thử lại.</p>}
    </div>
  );
}
