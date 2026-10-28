/**
 * Danh sách từ điển (R-51, §10.5): MỘT bảng cho cả hai loại — Loại · Nội dung (viết tắt →
 * nghĩa; hoặc các từ ngang nhau của bộ) · Nguồn · Trạng thái · Thao tác. Bộ đồng nghĩa đến
 * từ server (`listSynonymSets`, `group_id`), không còn gom phía FE.
 */
import { useEffect, useRef, useState } from "react";
import { Badge } from "@/components/ui";
import {
  type DictionarySetMeta, dictionarySourceLabel, dictionaryTypeLabel, setLiveTerms,
  setPendingMembers, shorthandStatusLabel,
} from "@/lib/kbShorthandApi";
import type { KbDictionaryLevel, KbShorthand, KbSynonymSet } from "@/lib/kbShorthandTypes";
import { DictionaryAbbrActions, DictionarySetActions } from "@/components/kb/DictionaryRowActions";
import { DictionaryAbbrEditDialog, DictionarySetEditDialog } from "@/components/kb/DictionaryEditDialogs";

const TD = "px-4 py-3";

function TypeCell({ label, id, shared }: { label: string; id: number; shared: boolean }) {
  return (
    <td className={TD}>
      <Badge className="bg-card-2 text-ink">{label}</Badge>
      <p className="mt-1 text-xs text-muted">#{id}</p>
      {shared && <Badge className="mt-1 bg-status-info-bg text-status-info">Dùng chung</Badge>}
    </td>
  );
}

function StatusCell({ status }: { status: string }) {
  const st = shorthandStatusLabel(status);
  return <td className={TD}><Badge className={st.cls}>{st.text}</Badge></td>;
}

export interface DictionaryTableProps {
  level: KbDictionaryLevel;
  abbreviations: KbShorthand[];
  sets: KbSynonymSet[];
  setMeta: Map<number, DictionarySetMeta>;
  /** Bộ vừa được mở từ lỗi `SYNONYM_TERM_TAKEN` — tô và cuộn tới. */
  focusGroupId: number | null;
}

export function DictionaryTable({ level, abbreviations, sets, setMeta, focusGroupId }: DictionaryTableProps) {
  const [editRow, setEditRow] = useState<KbShorthand | null>(null);
  const [editSet, setEditSet] = useState<KbSynonymSet | null>(null);
  const focusRef = useRef<HTMLTableRowElement | null>(null);
  useEffect(() => {
    focusRef.current?.scrollIntoView?.({ block: "center" });
  }, [focusGroupId, sets]);

  return (
    <div className="overflow-x-auto rounded-2xl border border-line">
      <table className="w-full min-w-[56rem] text-left text-sm">
        <caption className="sr-only">Từ điển cách gọi của nhân viên</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            {["Loại", "Nội dung", "Nguồn", "Trạng thái", "Thao tác"].map((h) => (
              <th key={h} scope="col" className={TD}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {abbreviations.map((row) => (
            <tr key={`a-${row.id}`} className="border-t border-line-soft align-top">
              <TypeCell label={dictionaryTypeLabel("abbreviation")} id={row.id} shared={row.shared} />
              <td className={TD}>
                <span className="font-semibold text-ink">{row.term}</span>
                <span className="text-muted"> → </span>
                {row.expansion
                  ? <span className="text-ink">{row.expansion}</span>
                  : <em className="text-status-warn">chưa có nghĩa — điền trước khi duyệt</em>}
                {row.note && <p className="mt-1 text-xs text-muted">Ví dụ: {row.note}</p>}
              </td>
              <td className={`${TD} text-xs text-muted`}>{dictionarySourceLabel(row)}</td>
              <StatusCell status={row.status} />
              <td className={TD}>
                <DictionaryAbbrActions row={row} level={level} onEdit={() => setEditRow(row)} />
              </td>
            </tr>
          ))}
          {sets.map((set) => {
            const focused = set.group_id === focusGroupId;
            const pending = setPendingMembers(set);
            return (
              <tr
                key={`s-${set.shared ? "c" : "t"}-${set.group_id}`}
                ref={focused ? focusRef : undefined}
                data-focused={focused || undefined}
                className={`border-t border-line-soft align-top ${focused ? "bg-status-info-bg ring-2 ring-accent" : ""}`}
              >
                <TypeCell label={dictionaryTypeLabel("synonym")} id={set.group_id} shared={set.shared} />
                <td className={TD}>
                  <div className="flex flex-wrap gap-1">
                    {setLiveTerms(set).map((t) => <Badge key={t} className="bg-card-2 text-ink">{t}</Badge>)}
                  </div>
                  <p className="mt-1 text-xs text-muted">{setLiveTerms(set).length} từ ngang nhau</p>
                  {pending.length > 0 && (
                    <p className="mt-1 text-xs text-status-warn">
                      Đề xuất thêm vào bộ #{set.group_id}: {pending.map((p) => p.term).join(", ")}
                    </p>
                  )}
                </td>
                <td className={`${TD} text-xs text-muted`}>{dictionarySourceLabel(setMeta.get(set.group_id))}</td>
                <StatusCell status={set.status} />
                <td className={TD}>
                  <DictionarySetActions set={set} level={level} onEdit={() => setEditSet(set)} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {editRow && <DictionaryAbbrEditDialog row={editRow} onClose={() => setEditRow(null)} />}
      {editSet && <DictionarySetEditDialog set={editSet} onClose={() => setEditSet(null)} />}
    </div>
  );
}
