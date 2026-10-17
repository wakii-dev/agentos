/**
 * Đánh giá mẫu: danh sách đánh giá đã có + form gửi đánh giá của đơn vị.
 *
 * Backend (`routes_marketplace.py::review_listing`) chặn hai trường hợp bằng lỗi THẬT,
 * màn nói lại đúng lý do thay vì "có lỗi xảy ra":
 *   • 403 — phải cài mẫu trước khi đánh giá;
 *   • 409 — một đơn vị chỉ đánh giá một lần.
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Star } from "lucide-react";
import { ApiError } from "@/lib/http";
import { Button, Card, ErrorNote, Field } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { templatesApi, templatesErrorMessage, type TemplateReview } from "@/lib/templatesApi";

const RATINGS = [1, 2, 3, 4, 5] as const;

function Stars({ rating }: { rating: number }) {
  return (
    <span className="inline-flex items-center gap-0.5" aria-label={`${rating} trên 5 sao`}>
      {RATINGS.map((r) => (
        <Star
          key={r}
          className={r <= rating ? "h-3.5 w-3.5 text-status-warn" : "h-3.5 w-3.5 text-muted"}
          aria-hidden="true"
        />
      ))}
    </span>
  );
}

export function TemplateReviews({
  listingId, reviews, onReviewed,
}: {
  listingId: string;
  reviews: TemplateReview[];
  onReviewed?: () => void;
}) {
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [duplicate, setDuplicate] = useState(false);

  const submit = useMutation<TemplateReview>({
    mutationFn: () => templatesApi.review(listingId, { rating, comment: comment.trim() }),
    onSuccess: () => {
      setComment("");
      onReviewed?.();
    },
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409) setDuplicate(true);
    },
  });

  return (
    <Card>
      <h2 className="text-sm font-semibold text-ink">Đánh giá</h2>

      {reviews.length === 0 ? (
        <p className="mt-2 text-sm text-muted">Chưa có đánh giá nào cho mẫu này.</p>
      ) : (
        <ul role="list" className="mt-3 divide-y divide-line-soft">
          {reviews.map((r) => (
            <li key={r.id} className="py-3">
              <div className="flex items-center gap-2">
                <Stars rating={r.rating} />
                <span className="text-xs text-muted">{fmtDateTime(r.created_at)}</span>
              </div>
              {r.comment && <p className="mt-1 text-sm leading-6 text-ink">{r.comment}</p>}
            </li>
          ))}
        </ul>
      )}

      <div className="mt-4 border-t border-line-soft pt-4">
        <div className="grid gap-3 sm:grid-cols-[10rem_1fr]">
          <Field id="tpl-rating-input" label="Số sao">
            <select
              id="tpl-rating-input"
              className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              value={rating}
              onChange={(e) => setRating(Number(e.target.value))}
            >
              {RATINGS.map((r) => (
                <option key={r} value={r}>{`${r} sao`}</option>
              ))}
            </select>
          </Field>
          <Field id="tpl-comment" label="Nhận xét" hint="Không bắt buộc. Mỗi đơn vị gửi được một đánh giá.">
            <textarea
              id="tpl-comment"
              rows={2}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
              placeholder="Mẫu này giúp được gì cho công việc của bạn?"
            />
          </Field>
        </div>

        {submit.isError && (
          <div className="mt-3">
            <ErrorNote
              message={
                duplicate
                  ? "Đơn vị của bạn đã đánh giá mẫu này."
                  : templatesErrorMessage(submit.error, "Không gửi được đánh giá — vui lòng thử lại.")
              }
            />
          </div>
        )}
        {submit.isSuccess && (
          <p className="mt-3 text-sm text-status-ok" role="status">Đã gửi đánh giá.</p>
        )}

        <Button
          className="mt-3"
          disabled={submit.isPending || submit.isSuccess || duplicate}
          onClick={() => submit.mutate()}
        >
          {submit.isPending ? "Đang gửi…" : "Gửi đánh giá"}
        </Button>
      </div>
    </Card>
  );
}
