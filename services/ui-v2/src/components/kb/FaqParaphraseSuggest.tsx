/**
 * R-11 (#8, #11) — AI **đề xuất** cách hỏi tương đương, người chốt.
 *
 * Luồng HITL có chủ đích: `POST /kb/faq/{id}/paraphrase-suggestions` KHÔNG lưu gì.
 * Người duyệt tick những câu dùng được, sửa chữ nếu cần, rồi mới `PATCH paraphrases`
 * — nên không có chữ nào vào khoá tìm kiếm mà không qua một con người.
 *
 * Model không dùng được ⇒ backend trả **503** kèm `message_vi` (không trả mảng
 * rỗng, vì mảng rỗng sẽ bị đọc thành "FAQ này không cần cách hỏi nào").
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { faqErrorMessage, kbFaqApi } from "@/lib/kbFaqApi";
import { MAX_PARAPHRASES } from "@/lib/kbFaqTypes";
import { Button, ErrorNote, TextInput } from "@/components/ui";

interface Candidate {
  /** Chữ gốc model đề xuất — giữ để người duyệt biết mình đã sửa gì. */
  original: string;
  text: string;
  checked: boolean;
}

export function FaqParaphraseSuggest({
  faqId, existingCount, onAdd,
}: {
  faqId: number;
  /** Số cách hỏi đang có — để biết còn mấy chỗ trống trong trần 10. */
  existingCount: number;
  /** Trả về các câu ĐÃ CHỌN (đã sửa) cho form gọi; form mới là nơi lưu. */
  onAdd: (chosen: string[]) => void;
}) {
  const [candidates, setCandidates] = useState<Candidate[] | null>(null);
  const [error, setError] = useState("");

  const ask = useMutation({
    mutationFn: () => kbFaqApi.paraphraseSuggestions(faqId),
    onMutate: () => {
      setError("");
      setCandidates(null);
    },
    onSuccess: (data) => {
      const rows = (data.suggestions ?? []).map((s) => ({ original: s, text: s, checked: false }));
      setCandidates(rows);
      if (rows.length === 0) {
        // Backend đã lọc trùng + bỏ câu hỏi gốc, nên rỗng = "không có gì mới".
        setError("Chưa có cách hỏi nào mới so với những cách hỏi đang lưu.");
      }
    },
    onError: (err) =>
      setError(faqErrorMessage(err, "Chưa đề xuất được cách hỏi — vui lòng thử lại sau.")),
  });

  const slots = Math.max(0, MAX_PARAPHRASES - existingCount);
  const chosen = (candidates ?? []).filter((c) => c.checked && c.text.trim());

  const toggle = (i: number) =>
    setCandidates((prev) =>
      (prev ?? []).map((c, idx) => (idx === i ? { ...c, checked: !c.checked } : c)));

  const edit = (i: number, text: string) =>
    setCandidates((prev) => (prev ?? []).map((c, idx) => (idx === i ? { ...c, text } : c)));

  const add = () => {
    onAdd(chosen.map((c) => c.text.trim()));
    setCandidates(null);
  };

  return (
    <div className="flex flex-col gap-2 rounded-xl border border-line-soft bg-card-2 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant="ghost"
          className="px-3 py-1.5 text-xs"
          onClick={() => ask.mutate()}
          disabled={ask.isPending || slots === 0}
        >
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          {ask.isPending ? "Đang hỏi Tím…" : "Gợi ý cách hỏi"}
        </Button>
        <span className="text-xs text-muted">
          {slots === 0
            ? `Đã đủ ${MAX_PARAPHRASES} cách hỏi — bỏ bớt rồi mới thêm được.`
            : `Còn ${slots} chỗ. Tím chỉ đề xuất, anh chị chọn rồi lưu mới có hiệu lực.`}
        </span>
      </div>

      {error && <ErrorNote message={error} />}

      {candidates && candidates.length > 0 && (
        <>
          <ul className="flex flex-col gap-2">
            {candidates.map((c, i) => (
              <li key={`${c.original}-${i}`} className="flex items-start gap-2">
                <input
                  id={`faq-${faqId}-sg-${i}`}
                  type="checkbox"
                  checked={c.checked}
                  onChange={() => toggle(i)}
                  className="mt-2 h-4 w-4 rounded border-line text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                />
                <label htmlFor={`faq-${faqId}-sg-${i}`} className="sr-only">
                  Dùng cách hỏi: {c.original}
                </label>
                <TextInput
                  className="min-w-0 flex-1"
                  aria-label={`Sửa cách hỏi đề xuất: ${c.original}`}
                  value={c.text}
                  maxLength={200}
                  onChange={(e) => edit(i, e.target.value)}
                />
              </li>
            ))}
          </ul>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              className="px-3 py-1.5 text-xs"
              onClick={add}
              disabled={chosen.length === 0}
            >
              Thêm {chosen.length > 0 ? `${chosen.length} ` : ""}cách hỏi đã chọn
            </Button>
            <Button
              type="button"
              variant="ghost"
              className="px-3 py-1.5 text-xs"
              onClick={() => setCandidates(null)}
            >
              Bỏ
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
