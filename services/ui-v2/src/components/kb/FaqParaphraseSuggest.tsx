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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  noneNew: { id: "kb.faq-paraphrase-suggest.none-new", defaultMessage: "Chưa có cách hỏi nào mới so với những cách hỏi đang lưu.", description: "Tím không có cách hỏi mới" },
  error: { id: "kb.faq-paraphrase-suggest.error", defaultMessage: "Chưa đề xuất được cách hỏi — vui lòng thử lại sau.", description: "Lỗi đề xuất cách hỏi" },
  asking: { id: "kb.faq-paraphrase-suggest.asking", defaultMessage: "Đang hỏi Tím…", description: "Nút khi đang gọi Tím" },
  suggest: { id: "kb.faq-paraphrase-suggest.suggest", defaultMessage: "Gợi ý cách hỏi", description: "Nút gợi ý cách hỏi" },
  full: { id: "kb.faq-paraphrase-suggest.full", defaultMessage: "Đã đủ {max} cách hỏi — bỏ bớt rồi mới thêm được.", description: "Đã đủ số cách hỏi tối đa" },
  slots: { id: "kb.faq-paraphrase-suggest.slots", defaultMessage: "Còn {n} chỗ. Tím chỉ đề xuất, anh chị chọn rồi lưu mới có hiệu lực.", description: "Số chỗ còn lại" },
  use: { id: "kb.faq-paraphrase-suggest.use", defaultMessage: "Dùng cách hỏi: {text}", description: "Nhãn ẩn ô chọn đề xuất" },
  editAria: { id: "kb.faq-paraphrase-suggest.edit-aria", defaultMessage: "Sửa cách hỏi đề xuất: {text}", description: "aria-label ô sửa đề xuất" },
  addChosen: { id: "kb.faq-paraphrase-suggest.add-chosen", defaultMessage: "Thêm cách hỏi đã chọn", description: "Nút thêm khi chưa chọn" },
  addChosenN: { id: "kb.faq-paraphrase-suggest.add-chosen-n", defaultMessage: "Thêm {n} cách hỏi đã chọn", description: "Nút thêm kèm số đã chọn" },
  dismiss: { id: "kb.faq-paraphrase-suggest.dismiss", defaultMessage: "Bỏ", description: "Nút bỏ đề xuất" },
});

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
        setError(t(MSG.noneNew));
      }
    },
    onError: (err) =>
      setError(faqErrorMessage(err, t(MSG.error))),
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
          {ask.isPending ? t(MSG.asking) : t(MSG.suggest)}
        </Button>
        <span className="text-xs text-muted">
          {slots === 0
            ? t(MSG.full, { max: MAX_PARAPHRASES })
            : t(MSG.slots, { n: slots })}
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
                  {t(MSG.use, { text: c.original })}
                </label>
                <TextInput
                  className="min-w-0 flex-1"
                  aria-label={t(MSG.editAria, { text: c.original })}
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
              {chosen.length > 0 ? t(MSG.addChosenN, { n: chosen.length }) : t(MSG.addChosen)}
            </Button>
            <Button
              type="button"
              variant="ghost"
              className="px-3 py-1.5 text-xs"
              onClick={() => setCandidates(null)}
            >
              {t(MSG.dismiss)}
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
