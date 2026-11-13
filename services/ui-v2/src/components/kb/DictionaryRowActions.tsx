/**
 * Thao tác trên một mục từ điển (R-51, §10.5) — chỉ Cấp 2 / Quản trị; Cấp 1 thấy "—".
 * Mục dùng chung chỉ đọc với mọi vai (R-42: không nút nào, backend cũng trả 409
 * `SHARED_ENTRY_READONLY`).
 *  - Đề xuất: Duyệt · Bỏ · Sửa (viết tắt chưa có nghĩa ⇒ "Điền nghĩa"; duyệt khi nghĩa rỗng
 *    ⇒ 422 `EXPANSION_REQUIRED`).
 *  - Đang dùng: Bỏ · Sửa. Bộ đang dùng có đề xuất thêm (AI "thêm vào bộ X") ⇒ "Duyệt thêm"
 *    + bỏ từng từ đề xuất.
 *  - Đã bỏ: Dùng lại (bộ trùng từ với bộ đang dùng ⇒ 409 `SYNONYM_TERM_TAKEN`).
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  dictionaryCanReview, type DictionaryRuleError, dictionaryRuleErrorOf, kbShorthandApi,
  setPendingMembers,
} from "@/lib/kbShorthandApi";
import type { KbDictionaryLevel, KbShorthand, KbSynonymSet } from "@/lib/kbShorthandTypes";
import { Button } from "@/components/ui";
import { DictionaryErrorNote } from "@/components/kb/DictionaryErrorNote";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  updateError: { id: "kb.dictionary-row-actions.update-error", defaultMessage: "Không cập nhật được mục này.", description: "Lỗi" },
  sharedRo: { id: "kb.dictionary-row-actions.shared-ro", defaultMessage: "Dùng chung — chỉ đọc", description: "Mục dùng chung" },
  rowLabel: { id: "kb.dictionary-row-actions.row-label", defaultMessage: "mục từ điển {term}", description: "Tên mục cho aria-label" },
  setLabel: { id: "kb.dictionary-row-actions.set-label", defaultMessage: "mục từ điển bộ #{id}", description: "Tên bộ cho aria-label" },
  approveAria: { id: "kb.dictionary-row-actions.approve-aria", defaultMessage: "Duyệt {label}", description: "aria-label" },
  rejectAria: { id: "kb.dictionary-row-actions.reject-aria", defaultMessage: "Bỏ {label}", description: "aria-label" },
  reuseAria: { id: "kb.dictionary-row-actions.reuse-aria", defaultMessage: "Dùng lại {label}", description: "aria-label" },
  approve: { id: "kb.dictionary-row-actions.approve", defaultMessage: "Duyệt", description: "Nút duyệt" },
  reject: { id: "kb.dictionary-row-actions.reject", defaultMessage: "Bỏ", description: "Nút bỏ" },
  reuse: { id: "kb.dictionary-row-actions.reuse", defaultMessage: "Dùng lại", description: "Nút dùng lại" },
  editMeaningAria: { id: "kb.dictionary-row-actions.edit-meaning-aria", defaultMessage: "Sửa nghĩa {term}", description: "aria-label" },
  editMeaning: { id: "kb.dictionary-row-actions.edit-meaning", defaultMessage: "Sửa nghĩa", description: "Nút" },
  fillMeaning: { id: "kb.dictionary-row-actions.fill-meaning", defaultMessage: "Điền nghĩa", description: "Nút" },
  editSetAria: { id: "kb.dictionary-row-actions.edit-set-aria", defaultMessage: "Sửa bộ #{id}", description: "aria-label" },
  editSet: { id: "kb.dictionary-row-actions.edit-set", defaultMessage: "Sửa bộ", description: "Nút" },
  approveAddAria: { id: "kb.dictionary-row-actions.approve-add-aria", defaultMessage: "Duyệt thêm {terms} vào bộ #{id}", description: "aria-label" },
  approveAdd: { id: "kb.dictionary-row-actions.approve-add", defaultMessage: "Duyệt thêm", description: "Nút duyệt thêm từ" },
  dropAria: { id: "kb.dictionary-row-actions.drop-aria", defaultMessage: "Bỏ đề xuất thêm {term}", description: "aria-label" },
  drop: { id: "kb.dictionary-row-actions.drop", defaultMessage: "Bỏ “{term}”", description: "Nút bỏ một từ đề xuất" },
});

const BTN = "px-2 py-1 text-xs";

function useDictionaryWrite<T>(fn: (arg: T) => Promise<unknown>) {
  const qc = useQueryClient();
  const [error, setError] = useState<DictionaryRuleError | null>(null);
  const m = useMutation({
    mutationFn: fn,
    onMutate: () => setError(null),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["kb", "shorthand"] }),
    onError: (err) => setError(dictionaryRuleErrorOf(err, t(MSG.updateError))),
  });
  return { run: m.mutate, pending: m.isPending, error };
}

function ReadOnly({ shared, level }: { shared: boolean; level: KbDictionaryLevel }) {
  if (shared) return <span className="text-xs text-muted">{t(MSG.sharedRo)}</span>;
  return dictionaryCanReview(level) ? null : <span className="text-xs text-muted">—</span>;
}

export function DictionaryAbbrActions(
  { row, level, onEdit }: { row: KbShorthand; level: KbDictionaryLevel; onEdit: () => void },
) {
  const w = useDictionaryWrite((status: "active" | "rejected") => kbShorthandApi.patchShorthand(row.id, { status }));
  if (row.shared || !dictionaryCanReview(level)) return <ReadOnly shared={row.shared} level={level} />;
  const label = t(MSG.rowLabel, { term: row.term });
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap gap-1">
        {row.status === "proposed" && (
          <Button className={BTN} disabled={w.pending} onClick={() => w.run("active")} aria-label={t(MSG.approveAria, { label })}>
            {t(MSG.approve)}
          </Button>
        )}
        {row.status !== "rejected" && (
          <Button variant="ghost" className={BTN} disabled={w.pending} onClick={() => w.run("rejected")} aria-label={t(MSG.rejectAria, { label })}>
            {t(MSG.reject)}
          </Button>
        )}
        {row.status !== "rejected" && (
          <Button variant="ghost" className={BTN} onClick={onEdit} aria-label={t(MSG.editMeaningAria, { term: row.term })}>
            {row.expansion ? t(MSG.editMeaning) : t(MSG.fillMeaning)}
          </Button>
        )}
        {row.status === "rejected" && (
          <Button variant="ghost" className={BTN} disabled={w.pending} onClick={() => w.run("active")} aria-label={t(MSG.reuseAria, { label })}>
            {t(MSG.reuse)}
          </Button>
        )}
      </div>
      {w.error && <DictionaryErrorNote error={w.error} />}
    </div>
  );
}

type SetVerb = "approve" | "reject" | "reuse";

export function DictionarySetActions(
  { set, level, onEdit }: { set: KbSynonymSet; level: KbDictionaryLevel; onEdit: () => void },
) {
  const w = useDictionaryWrite((verb: SetVerb) => kbShorthandApi.transitionSynonymSet(set.group_id, verb, set.row_version));
  const drop = useDictionaryWrite((id: number) => kbShorthandApi.patchShorthand(id, { status: "rejected" }));
  if (set.shared || !dictionaryCanReview(level)) return <ReadOnly shared={set.shared} level={level} />;
  const label = t(MSG.setLabel, { id: set.group_id });
  const pending = setPendingMembers(set);
  const error = w.error ?? drop.error;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap gap-1">
        {set.status === "proposed" && (
          <Button className={BTN} disabled={w.pending} onClick={() => w.run("approve")} aria-label={t(MSG.approveAria, { label })}>
            {t(MSG.approve)}
          </Button>
        )}
        {set.status !== "rejected" && (
          <Button variant="ghost" className={BTN} disabled={w.pending} onClick={() => w.run("reject")} aria-label={t(MSG.rejectAria, { label })}>
            {t(MSG.reject)}
          </Button>
        )}
        {set.status !== "rejected" && (
          <Button variant="ghost" className={BTN} onClick={onEdit} aria-label={t(MSG.editSetAria, { id: set.group_id })}>
            {t(MSG.editSet)}
          </Button>
        )}
        {set.status === "rejected" && (
          <Button variant="ghost" className={BTN} disabled={w.pending} onClick={() => w.run("reuse")} aria-label={t(MSG.reuseAria, { label })}>
            {t(MSG.reuse)}
          </Button>
        )}
      </div>
      {pending.length > 0 && (
        <div className="flex flex-wrap items-center gap-1 text-xs">
          <Button
            className={BTN}
            disabled={w.pending}
            onClick={() => w.run("approve")}
            aria-label={t(MSG.approveAddAria, { terms: pending.map((p) => p.term).join(", "), id: set.group_id })}
          >
            {t(MSG.approveAdd)}
          </Button>
          {pending.filter((p) => p.id != null).map((p) => (
            <Button
              key={p.term}
              variant="ghost"
              className={BTN}
              disabled={drop.pending}
              onClick={() => drop.run(p.id as number)}
              aria-label={t(MSG.dropAria, { term: p.term })}
            >
              {t(MSG.drop, { term: p.term })}
            </Button>
          ))}
        </div>
      )}
      {error && <DictionaryErrorNote error={error} />}
    </div>
  );
}
