/**
 * Danh sách từ của MỘT bộ đồng nghĩa (R-51, ADR-0098 §2): mỗi từ một dòng, thêm / xoá
 * từng dòng, 2–10 dòng. Thuần controlled — dùng chung cho form thêm và hộp sửa bộ.
 */
import { Plus, X } from "lucide-react";
import { Button, TextInput } from "@/components/ui";
import { SYNONYM_SET_MAX, SYNONYM_SET_MIN } from "@/lib/kbShorthandApi";

export function SynonymTermRows({
  idPrefix, terms, onChange,
}: { idPrefix: string; terms: string[]; onChange: (next: string[]) => void }) {
  const full = terms.length >= SYNONYM_SET_MAX;
  const set = (i: number, v: string) => onChange(terms.map((t, j) => (j === i ? v : t)));
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="text-sm font-medium text-ink">Các từ trong bộ</legend>
      {terms.map((t, i) => (
        <div key={i} className="flex items-center gap-2">
          <TextInput
            id={`${idPrefix}-term-${i}`}
            aria-label={`Từ ${i + 1} trong bộ`}
            className="w-72"
            value={t}
            maxLength={64}
            onChange={(e) => set(i, e.target.value)}
          />
          <button
            type="button"
            aria-label={`Xoá từ ${i + 1}`}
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
          Thêm từ
        </Button>
        <span className="text-xs text-muted">Còn {SYNONYM_SET_MAX - terms.length} chỗ</span>
      </div>
    </fieldset>
  );
}
