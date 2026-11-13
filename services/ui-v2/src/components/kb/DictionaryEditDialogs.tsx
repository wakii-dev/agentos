/**
 * Hai hộp sửa của tab "Từ điển" (Cấp 2 / Quản trị, R-51):
 *  - **Viết tắt** — "Điền nghĩa" / "Sửa nghĩa" (`PATCH /kb/shorthand/{id}` chỉ nhận nghĩa;
 *    một từ viết tắt chỉ có MỘT nghĩa, ADR-0098 §1);
 *  - **Bộ đồng nghĩa** — "Sửa bộ": bộ trở thành đúng danh sách 2–10 từ
 *    (`PUT …/synonym-sets/{group_id}` + `row_version`); từ bị bỏ khỏi bộ ⇒ Đã bỏ.
 * Lỗi 409/422 hiện đúng lý do; `SYNONYM_TERM_TAKEN` mở bộ đang giữ từ.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  type DictionaryRuleError, dictionaryRuleErrorOf, kbShorthandApi, normalizeTerms, SYNONYM_SET_MAX,
  SYNONYM_SET_MIN,
} from "@/lib/kbShorthandApi";
import type { KbShorthand, KbSynonymSet } from "@/lib/kbShorthandTypes";
import { ERROR_CODE_MESSAGES } from "@/lib/kbFaqLabels";
import { Button, Field, TextInput } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { DictionaryErrorNote } from "@/components/kb/DictionaryErrorNote";
import { SynonymTermRows } from "@/components/kb/SynonymTermRows";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  cancel: { id: "kb.dictionary-edit-dialogs.cancel", defaultMessage: "Huỷ bỏ", description: "Nút" },
  saving: { id: "kb.dictionary-edit-dialogs.saving", defaultMessage: "Đang lưu…", description: "Đang lưu" },
  save: { id: "kb.dictionary-edit-dialogs.save", defaultMessage: "Lưu", description: "Nút" },
  saveMeaningError: { id: "kb.dictionary-edit-dialogs.save-meaning-error", defaultMessage: "Không lưu được nghĩa.", description: "Lỗi" },
  abbrTitle: { id: "kb.dictionary-edit-dialogs.abbr-title", defaultMessage: "Viết tắt #{id} — {term}", description: "Tiêu đề hộp thoại sửa viết tắt" },
  expansion: { id: "kb.dictionary-edit-dialogs.expansion", defaultMessage: "Nghĩa đầy đủ", description: "Nhãn ô" },
  expansionHint: { id: "kb.dictionary-edit-dialogs.expansion-hint", defaultMessage: "Viết tắt chỉ có 1 nghĩa.", description: "Gợi ý" },
  saveSetError: { id: "kb.dictionary-edit-dialogs.save-set-error", defaultMessage: "Không lưu được bộ đồng nghĩa.", description: "Lỗi" },
  setSize: { id: "kb.dictionary-edit-dialogs.set-size", defaultMessage: "{rule} (đang có {n} từ khác nhau).", description: "Lỗi số từ trong bộ" },
  setTitle: { id: "kb.dictionary-edit-dialogs.set-title", defaultMessage: "Sửa bộ đồng nghĩa #{id}", description: "Tiêu đề" },
  setNote: { id: "kb.dictionary-edit-dialogs.set-note", defaultMessage: "Các từ ngang nhau, không có từ chuẩn. Từ bị xoá khỏi danh sách chuyển sang Đã bỏ.", description: "Ghi chú" },
  setLive: { id: "kb.dictionary-edit-dialogs.set-live", defaultMessage: " Lưu xong có hiệu lực ngay cho chatbot.", description: "Hậu tố (giữ dấu cách đầu)" },
});

function Footer({ pending, onSave, onClose }: { pending: boolean; onSave: () => void; onClose: () => void }) {
  return (
    <>
      <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
      <Button disabled={pending} onClick={onSave}>{pending ? t(MSG.saving) : t(MSG.save)}</Button>
    </>
  );
}

export function DictionaryAbbrEditDialog({ row, onClose }: { row: KbShorthand; onClose: () => void }) {
  const qc = useQueryClient();
  const [expansion, setExpansion] = useState(row.expansion ?? "");
  const [error, setError] = useState<DictionaryRuleError | null>(null);
  const save = useMutation({
    mutationFn: () => kbShorthandApi.patchShorthand(row.id, { expansion: expansion.trim() }),
    onMutate: () => setError(null),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["kb", "shorthand"] });
      onClose();
    },
    onError: (err) => setError(dictionaryRuleErrorOf(err, t(MSG.saveMeaningError))),
  });
  return (
    <Modal
      open
      onClose={onClose}
      title={t(MSG.abbrTitle, { id: row.id, term: row.term })}
      footer={<Footer pending={save.isPending} onSave={() => save.mutate()} onClose={onClose} />}
    >
      <div className="flex flex-col gap-3">
        <Field id="kb-dict-edit-expansion" label={t(MSG.expansion)} hint={t(MSG.expansionHint)}>
          <TextInput
            id="kb-dict-edit-expansion"
            value={expansion}
            maxLength={200}
            onChange={(e) => setExpansion(e.target.value)}
          />
        </Field>
        {error && <DictionaryErrorNote error={error} onNavigate={onClose} />}
      </div>
    </Modal>
  );
}

export function DictionarySetEditDialog({ set, onClose }: { set: KbSynonymSet; onClose: () => void }) {
  const qc = useQueryClient();
  const [terms, setTerms] = useState<string[]>(() => {
    // Giữ cả thành viên chờ duyệt (PUT `status=null` giữ trạng thái từng thành viên).
    const live = set.members
      .filter((m) => set.status === "rejected" || m.status !== "rejected").map((m) => m.term);
    return live.length >= SYNONYM_SET_MIN ? live : [...live, ...Array(SYNONYM_SET_MIN - live.length).fill("")];
  });
  const [error, setError] = useState<DictionaryRuleError | null>(null);
  const save = useMutation({
    mutationFn: () =>
      kbShorthandApi.putSynonymSet(set.group_id, { terms: normalizeTerms(terms), row_version: set.row_version }),
    onMutate: () => setError(null),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["kb", "shorthand"] });
      onClose();
    },
    onError: (err) => setError(dictionaryRuleErrorOf(err, t(MSG.saveSetError))),
  });
  const submit = () => {
    const n = normalizeTerms(terms).length;
    if (n < SYNONYM_SET_MIN || n > SYNONYM_SET_MAX) {
      setError({ code: null, message: t(MSG.setSize, { rule: ERROR_CODE_MESSAGES.SYNONYM_SET_SIZE, n }) });
      return;
    }
    save.mutate();
  };
  return (
    <Modal
      open
      onClose={onClose}
      title={t(MSG.setTitle, { id: set.group_id })}
      footer={<Footer pending={save.isPending} onSave={submit} onClose={onClose} />}
    >
      <div className="flex flex-col gap-3">
        <SynonymTermRows idPrefix="kb-dict-edit" terms={terms} onChange={setTerms} />
        <p className="text-xs text-muted">
          {t(MSG.setNote)}
          {set.status === "active" ? t(MSG.setLive) : ""}
        </p>
        {error && <DictionaryErrorNote error={error} onNavigate={onClose} />}
      </div>
    </Modal>
  );
}
