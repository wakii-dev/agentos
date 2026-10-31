/**
 * Thêm / đề xuất một mục từ điển (R-51, §10.5): chọn loại Viết tắt (1 từ ↔ 1 nghĩa) hoặc
 * Bộ đồng nghĩa (2–10 từ ngang nhau). Không gửi `status`: backend tự quyết theo cấp —
 * Cấp 1 ⇒ Đề xuất ("Gửi đề xuất"), Cấp 2 / Quản trị ⇒ Đang dùng ("+ Thêm vào từ điển").
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Plus, Send } from "lucide-react";
import {
  DICTIONARY_TYPES, dictionaryCanReview, type DictionaryRuleError, dictionaryRuleErrorOf,
  kbShorthandApi, normalizeTerms, SYNONYM_SET_MAX, SYNONYM_SET_MIN,
} from "@/lib/kbShorthandApi";
import type { KbDictionaryLevel, KbShorthandKind } from "@/lib/kbShorthandTypes";
import { ERROR_CODE_MESSAGES } from "@/lib/kbFaqLabels";
import { Button, Card, Field, TextInput } from "@/components/ui";
import { DictionaryErrorNote } from "@/components/kb/DictionaryErrorNote";
import { SynonymTermRows } from "@/components/kb/SynonymTermRows";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  saveError: { id: "kb.dictionary-add-form.save-error", defaultMessage: "Không lưu được mục từ điển.", description: "Lỗi" },
  setSize: { id: "kb.dictionary-add-form.set-size", defaultMessage: "{rule} (đang có {n} từ khác nhau).", description: "Lỗi số từ trong bộ; {rule} = câu luật" },
  needBoth: { id: "kb.dictionary-add-form.need-both", defaultMessage: "Nhập đủ từ viết tắt và nghĩa đầy đủ.", description: "Lỗi thiếu" },
  addTitle: { id: "kb.dictionary-add-form.add-title", defaultMessage: "Thêm mục từ điển", description: "Tiêu đề (Cấp 2)" },
  proposeTitle: { id: "kb.dictionary-add-form.propose-title", defaultMessage: "Đề xuất mục từ điển", description: "Tiêu đề (Cấp 1)" },
  authorNote: { id: "kb.dictionary-add-form.author-note", defaultMessage: "Nhân viên soạn gửi đề xuất; mục vào trạng thái <b>Đề xuất</b>, chờ Trưởng bộ phận hoặc Quản trị duyệt.", description: "Ghi chú cho Cấp 1; <b> in đậm" },
  type: { id: "kb.dictionary-add-form.type", defaultMessage: "Loại", description: "Nhãn chọn loại" },
  term: { id: "kb.dictionary-add-form.term", defaultMessage: "Từ viết tắt", description: "Nhãn ô" },
  termHint: { id: "kb.dictionary-add-form.term-hint", defaultMessage: "Ví dụ: ksk, bhxh.", description: "Gợi ý (ví dụ viết tắt tiếng Việt)" },
  expansion: { id: "kb.dictionary-add-form.expansion", defaultMessage: "Nghĩa đầy đủ", description: "Nhãn ô" },
  expansionHint: { id: "kb.dictionary-add-form.expansion-hint", defaultMessage: "Ví dụ: khám sức khoẻ.", description: "Gợi ý" },
  saving: { id: "kb.dictionary-add-form.saving", defaultMessage: "Đang lưu…", description: "Đang lưu" },
  add: { id: "kb.dictionary-add-form.add", defaultMessage: "Thêm vào từ điển", description: "Nút" },
  propose: { id: "kb.dictionary-add-form.propose", defaultMessage: "Gửi đề xuất", description: "Nút" },
});

const EMPTY_SET = ["", "", ""];

export function DictionaryAddForm({ level, onDone }: { level: KbDictionaryLevel; onDone: () => void }) {
  const lead = dictionaryCanReview(level);
  const [type, setType] = useState<KbShorthandKind>("abbreviation");
  const [term, setTerm] = useState("");
  const [expansion, setExpansion] = useState("");
  const [terms, setTerms] = useState<string[]>(EMPTY_SET);
  const [error, setError] = useState<DictionaryRuleError | null>(null);
  const local = (message: string) => setError({ code: null, message });

  const save = useMutation({
    mutationFn: async () => {
      if (type === "synonym") {
        await kbShorthandApi.createSynonymSet({ terms: normalizeTerms(terms) });
      } else {
        await kbShorthandApi.createShorthand({
          term: term.trim(), expansion: expansion.trim(), kind: "abbreviation",
        });
      }
    },
    onMutate: () => setError(null),
    onSuccess: () => {
      setTerm("");
      setExpansion("");
      setTerms(EMPTY_SET);
      onDone();
    },
    onError: (err) => setError(dictionaryRuleErrorOf(err, t(MSG.saveError))),
  });

  const submit = () => {
    if (type === "synonym") {
      const n = normalizeTerms(terms).length;
      if (n < SYNONYM_SET_MIN || n > SYNONYM_SET_MAX) {
        return local(t(MSG.setSize, { rule: ERROR_CODE_MESSAGES.SYNONYM_SET_SIZE, n }));
      }
    } else if (!term.trim() || !expansion.trim()) {
      return local(t(MSG.needBoth));
    }
    save.mutate();
  };
  const hint = DICTIONARY_TYPES.find((t) => t.id === type)?.hint ?? "";

  return (
    <Card>
      <h3 className="text-base font-semibold text-ink">{lead ? t(MSG.addTitle) : t(MSG.proposeTitle)}</h3>
      {!lead && (
        <p className="mt-2 rounded-xl bg-status-info-bg px-3 py-2 text-sm text-status-info">
          {tNode(MSG.authorNote, { b: (c) => <strong>{c}</strong> })}
        </p>
      )}
      <form
        className="mt-4 flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <fieldset className="flex flex-wrap gap-6">
          <legend className="mb-1 text-sm font-medium text-ink">{t(MSG.type)}</legend>
          {DICTIONARY_TYPES.map((t) => (
            <label key={t.id} className="flex items-center gap-2 text-sm text-ink">
              <input
                type="radio"
                name="kb-dict-add-type"
                value={t.id}
                checked={type === t.id}
                onChange={() => {
                  setType(t.id);
                  setError(null);
                }}
              />
              {t.option}
            </label>
          ))}
        </fieldset>
        {type === "synonym" ? (
          <SynonymTermRows idPrefix="kb-dict-add" terms={terms} onChange={setTerms} />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field id="kb-dict-term" label={t(MSG.term)} hint={t(MSG.termHint)}>
              <TextInput id="kb-dict-term" value={term} maxLength={64} onChange={(e) => setTerm(e.target.value)} />
            </Field>
            <Field id="kb-dict-expansion" label={t(MSG.expansion)} hint={t(MSG.expansionHint)}>
              <TextInput
                id="kb-dict-expansion"
                value={expansion}
                maxLength={200}
                onChange={(e) => setExpansion(e.target.value)}
              />
            </Field>
          </div>
        )}
        <p className="text-xs text-muted">{hint}</p>
        {error && <DictionaryErrorNote error={error} />}
        <Button type="submit" className="self-start" disabled={save.isPending}>
          {lead ? <Plus className="h-4 w-4" aria-hidden="true" /> : <Send className="h-4 w-4" aria-hidden="true" />}
          {save.isPending ? t(MSG.saving) : lead ? t(MSG.add) : t(MSG.propose)}
        </Button>
      </form>
    </Card>
  );
}
