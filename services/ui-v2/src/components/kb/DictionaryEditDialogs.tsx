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

function Footer({ pending, onSave, onClose }: { pending: boolean; onSave: () => void; onClose: () => void }) {
  return (
    <>
      <Button variant="ghost" onClick={onClose}>Huỷ bỏ</Button>
      <Button disabled={pending} onClick={onSave}>{pending ? "Đang lưu…" : "Lưu"}</Button>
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
    onError: (err) => setError(dictionaryRuleErrorOf(err, "Không lưu được nghĩa.")),
  });
  return (
    <Modal
      open
      onClose={onClose}
      title={`Viết tắt #${row.id} — ${row.term}`}
      footer={<Footer pending={save.isPending} onSave={() => save.mutate()} onClose={onClose} />}
    >
      <div className="flex flex-col gap-3">
        <Field id="kb-dict-edit-expansion" label="Nghĩa đầy đủ" hint="Viết tắt chỉ có 1 nghĩa.">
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
    onError: (err) => setError(dictionaryRuleErrorOf(err, "Không lưu được bộ đồng nghĩa.")),
  });
  const submit = () => {
    const n = normalizeTerms(terms).length;
    if (n < SYNONYM_SET_MIN || n > SYNONYM_SET_MAX) {
      setError({ code: null, message: `${ERROR_CODE_MESSAGES.SYNONYM_SET_SIZE} (đang có ${n} từ khác nhau).` });
      return;
    }
    save.mutate();
  };
  return (
    <Modal
      open
      onClose={onClose}
      title={`Sửa bộ đồng nghĩa #${set.group_id}`}
      footer={<Footer pending={save.isPending} onSave={submit} onClose={onClose} />}
    >
      <div className="flex flex-col gap-3">
        <SynonymTermRows idPrefix="kb-dict-edit" terms={terms} onChange={setTerms} />
        <p className="text-xs text-muted">
          Các từ ngang nhau, không có từ chuẩn. Từ bị xoá khỏi danh sách chuyển sang Đã bỏ.
          {set.status === "active" ? " Lưu xong có hiệu lực ngay cho chatbot." : ""}
        </p>
        {error && <DictionaryErrorNote error={error} onNavigate={onClose} />}
      </div>
    </Modal>
  );
}
