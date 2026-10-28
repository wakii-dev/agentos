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

const BTN = "px-2 py-1 text-xs";

function useDictionaryWrite<T>(fn: (arg: T) => Promise<unknown>) {
  const qc = useQueryClient();
  const [error, setError] = useState<DictionaryRuleError | null>(null);
  const m = useMutation({
    mutationFn: fn,
    onMutate: () => setError(null),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["kb", "shorthand"] }),
    onError: (err) => setError(dictionaryRuleErrorOf(err, "Không cập nhật được mục này.")),
  });
  return { run: m.mutate, pending: m.isPending, error };
}

function ReadOnly({ shared, level }: { shared: boolean; level: KbDictionaryLevel }) {
  if (shared) return <span className="text-xs text-muted">Dùng chung — chỉ đọc</span>;
  return dictionaryCanReview(level) ? null : <span className="text-xs text-muted">—</span>;
}

export function DictionaryAbbrActions(
  { row, level, onEdit }: { row: KbShorthand; level: KbDictionaryLevel; onEdit: () => void },
) {
  const w = useDictionaryWrite((status: "active" | "rejected") => kbShorthandApi.patchShorthand(row.id, { status }));
  if (row.shared || !dictionaryCanReview(level)) return <ReadOnly shared={row.shared} level={level} />;
  const label = `mục từ điển ${row.term}`;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap gap-1">
        {row.status === "proposed" && (
          <Button className={BTN} disabled={w.pending} onClick={() => w.run("active")} aria-label={`Duyệt ${label}`}>
            Duyệt
          </Button>
        )}
        {row.status !== "rejected" && (
          <Button variant="ghost" className={BTN} disabled={w.pending} onClick={() => w.run("rejected")} aria-label={`Bỏ ${label}`}>
            Bỏ
          </Button>
        )}
        {row.status !== "rejected" && (
          <Button variant="ghost" className={BTN} onClick={onEdit} aria-label={`Sửa nghĩa ${row.term}`}>
            {row.expansion ? "Sửa nghĩa" : "Điền nghĩa"}
          </Button>
        )}
        {row.status === "rejected" && (
          <Button variant="ghost" className={BTN} disabled={w.pending} onClick={() => w.run("active")} aria-label={`Dùng lại ${label}`}>
            Dùng lại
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
  const label = `mục từ điển bộ #${set.group_id}`;
  const pending = setPendingMembers(set);
  const error = w.error ?? drop.error;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap gap-1">
        {set.status === "proposed" && (
          <Button className={BTN} disabled={w.pending} onClick={() => w.run("approve")} aria-label={`Duyệt ${label}`}>
            Duyệt
          </Button>
        )}
        {set.status !== "rejected" && (
          <Button variant="ghost" className={BTN} disabled={w.pending} onClick={() => w.run("reject")} aria-label={`Bỏ ${label}`}>
            Bỏ
          </Button>
        )}
        {set.status !== "rejected" && (
          <Button variant="ghost" className={BTN} onClick={onEdit} aria-label={`Sửa bộ #${set.group_id}`}>
            Sửa bộ
          </Button>
        )}
        {set.status === "rejected" && (
          <Button variant="ghost" className={BTN} disabled={w.pending} onClick={() => w.run("reuse")} aria-label={`Dùng lại ${label}`}>
            Dùng lại
          </Button>
        )}
      </div>
      {pending.length > 0 && (
        <div className="flex flex-wrap items-center gap-1 text-xs">
          <Button
            className={BTN}
            disabled={w.pending}
            onClick={() => w.run("approve")}
            aria-label={`Duyệt thêm ${pending.map((p) => p.term).join(", ")} vào bộ #${set.group_id}`}
          >
            Duyệt thêm
          </Button>
          {pending.filter((p) => p.id != null).map((p) => (
            <Button
              key={p.term}
              variant="ghost"
              className={BTN}
              disabled={drop.pending}
              onClick={() => drop.run(p.id as number)}
              aria-label={`Bỏ đề xuất thêm ${p.term}`}
            >
              Bỏ “{p.term}”
            </Button>
          ))}
        </div>
      )}
      {error && <DictionaryErrorNote error={error} />}
    </div>
  );
}
