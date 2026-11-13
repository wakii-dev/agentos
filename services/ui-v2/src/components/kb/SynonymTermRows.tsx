/**
 * Danh sách từ của MỘT bộ đồng nghĩa (R-51, ADR-0098 §2): mỗi từ một dòng, thêm / xoá
 * từng dòng, 2–10 dòng. Thuần controlled — dùng chung cho form thêm và hộp sửa bộ.
 */
import { Plus, X } from "lucide-react";
import { Button, TextInput } from "@/components/ui";
import { SYNONYM_SET_MAX, SYNONYM_SET_MIN } from "@/lib/kbShorthandApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  legend: { id: "kb.synonym-term-rows.legend", defaultMessage: "Các từ trong bộ", description: "Tiêu đề nhóm ô" },
  termAria: { id: "kb.synonym-term-rows.term-aria", defaultMessage: "Từ {n} trong bộ", description: "aria-label ô từ" },
  removeAria: { id: "kb.synonym-term-rows.remove-aria", defaultMessage: "Xoá từ {n}", description: "aria-label nút xoá" },
  add: { id: "kb.synonym-term-rows.add", defaultMessage: "Thêm từ", description: "Nút thêm từ" },
  left: { id: "kb.synonym-term-rows.left", defaultMessage: "Còn {n} chỗ", description: "Số chỗ còn lại" },
});

export function SynonymTermRows({
  idPrefix, terms, onChange,
}: { idPrefix: string; terms: string[]; onChange: (next: string[]) => void }) {
  const full = terms.length >= SYNONYM_SET_MAX;
  const set = (i: number, v: string) => onChange(terms.map((t, j) => (j === i ? v : t)));
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="text-sm font-medium text-ink">{t(MSG.legend)}</legend>
      {terms.map((term, i) => (
        <div key={i} className="flex items-center gap-2">
          <TextInput
            id={`${idPrefix}-term-${i}`}
            aria-label={t(MSG.termAria, { n: i + 1 })}
            className="w-72"
            value={term}
            maxLength={64}
            onChange={(e) => set(i, e.target.value)}
          />
          <button
            type="button"
            aria-label={t(MSG.removeAria, { n: i + 1 })}
            disabled={terms.length <= SYNONYM_SET_MIN}
            onClick={() => onChange(terms.filter((_, j) => j !== i))}
            className="rounded-md p-1 text-muted transition hover:text-ink disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      ))}
      <div className="flex items-center gap-3">
        <Button
          type="button"
          variant="ghost"
          className="px-3 py-1.5 text-xs"
          disabled={full}
          onClick={() => onChange([...terms, ""])}
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          {t(MSG.add)}
        </Button>
        <span className="text-xs text-muted">{t(MSG.left, { n: SYNONYM_SET_MAX - terms.length })}</span>
      </div>
    </fieldset>
  );
}
