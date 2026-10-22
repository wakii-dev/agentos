/**
 * R-30 (ADR-0073) — **đề xuất** danh mục bằng AI, người chốt (HITL, 0 auto-apply).
 * Tách khỏi `DocumentUploadForm.tsx` cho gọn file, **không đổi hành vi**.
 *
 * `POST /kb/categories/suggest` KHÔNG ghi gì: nó trả một đề xuất, FE hiện kèm lý
 * do, người **chọn/sửa/bỏ** rồi mới áp vào ô danh mục của biểu mẫu. Không có
 * nhánh "tự điền": nhãn chỉ vào `category_id` qua đúng đường người lái.
 * Fail-closed — `{ suggestion: null }` hiện "chưa có đề xuất", không chặn nạp.
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type { KbCategory } from "@/lib/kbDocTypes";
import { Button, ErrorNote } from "@/components/ui";

export function CategorySuggest({
  title, categories, selectedId, onApply,
}: {
  /** Tiêu đề người đang gõ — chữ của văn bản để model phân loại (chưa có id). */
  title: string;
  categories: KbCategory[];
  selectedId: string;
  onApply: (categoryId: string) => void;
}) {
  // `null` = chưa hỏi; sau khi hỏi: hoặc một đề xuất, hoặc "không có đề xuất".
  const [suggested, setSuggested] = useState<{ id: number; label: string; reason: string } | null>(null);
  const [asked, setAsked] = useState(false);
  const [error, setError] = useState("");

  const ask = useMutation({
    mutationFn: () => kbApi.suggestCategory({ title: title.trim() }),
    onMutate: () => {
      setError("");
      setAsked(false);
      setSuggested(null);
    },
    onSuccess: (data) => {
      setAsked(true);
      const s = data.suggestion;
      if (!s) return; // fail-closed: không có đề xuất, không chặn gì.
      // slug backend bảo đảm là danh mục đang hoạt động ⇒ map ra id + nhãn để áp.
      const match = categories.find((c) => c.slug === s.slug);
      if (match) setSuggested({ id: match.id, label: match.label, reason: s.reason });
    },
    onError: (err) => setError(faqErrorMessage(err, "Chưa đề xuất được danh mục — thử lại sau.")),
  });

  const alreadyApplied = suggested != null && selectedId === String(suggested.id);

  return (
    <div className="mt-2 flex flex-col gap-2 rounded-xl border border-line-soft bg-card-2 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant="ghost"
          className="px-3 py-1.5 text-xs"
          onClick={() => ask.mutate()}
          disabled={ask.isPending || !title.trim()}
        >
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          {ask.isPending ? "Đang hỏi Tím…" : "Gợi ý danh mục"}
        </Button>
        <span className="text-xs text-muted">
          {title.trim()
            ? "Tím chỉ đề xuất — anh chị chọn rồi mới áp vào danh mục."
            : "Nhập tiêu đề trước để Tím đề xuất danh mục."}
        </span>
      </div>

      {error && <ErrorNote message={error} />}

      {asked && !suggested && !error && (
        <p className="text-xs text-muted">Chưa có đề xuất phù hợp — chọn danh mục thủ công nếu cần.</p>
      )}

      {suggested && (
        <div className="flex flex-col gap-2 rounded-lg border border-line bg-card p-2.5">
          <p className="text-sm text-ink">
            Đề xuất: <span className="font-semibold">{suggested.label}</span>
          </p>
          {suggested.reason && <p className="text-xs text-muted">{suggested.reason}</p>}
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              className="px-3 py-1.5 text-xs"
              onClick={() => onApply(String(suggested.id))}
              disabled={alreadyApplied}
            >
              {alreadyApplied ? "Đã áp dụng" : "Dùng đề xuất"}
            </Button>
            <Button
              type="button"
              variant="ghost"
              className="px-3 py-1.5 text-xs"
              onClick={() => setSuggested(null)}
            >
              Bỏ đề xuất
            </Button>
            <span className="text-xs text-muted">Có thể sửa lại ở ô danh mục bên trên trước khi tải lên.</span>
          </div>
        </div>
      )}
    </div>
  );
}
