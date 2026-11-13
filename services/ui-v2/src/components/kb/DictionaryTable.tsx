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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  shared: { id: "kb.dictionary-table.shared", defaultMessage: "Dùng chung", description: "Badge" },
  caption: { id: "kb.dictionary-table.caption", defaultMessage: "Từ điển cách gọi của nhân viên", description: "Caption" },
  colType: { id: "kb.dictionary-table.col-type", defaultMessage: "Loại", description: "Tiêu đề cột" },
  colContent: { id: "kb.dictionary-table.col-content", defaultMessage: "Nội dung", description: "Tiêu đề cột" },
  colSource: { id: "kb.dictionary-table.col-source", defaultMessage: "Nguồn", description: "Tiêu đề cột" },
  colStatus: { id: "kb.dictionary-table.col-status", defaultMessage: "Trạng thái", description: "Tiêu đề cột" },
  colActions: { id: "kb.dictionary-table.col-actions", defaultMessage: "Thao tác", description: "Tiêu đề cột" },
  noMeaning: { id: "kb.dictionary-table.no-meaning", defaultMessage: "chưa có nghĩa — điền trước khi duyệt", description: "Mục chưa có nghĩa" },
  example: { id: "kb.dictionary-table.example", defaultMessage: "Ví dụ: {note}", description: "Ví dụ kèm mục" },
  equivalent: { id: "kb.dictionary-table.equivalent", defaultMessage: "{n} từ ngang nhau", description: "Số từ trong bộ" },
  pendingAdd: { id: "kb.dictionary-table.pending-add", defaultMessage: "Đề xuất thêm vào bộ #{id}: {terms}", description: "Từ đề xuất thêm" },
});

const TD = "px-4 py-3";

function TypeCell({ label, id, shared }: { label: string; id: number; shared: boolean }) {
  return (
    <td className={TD}>
      <Badge className="bg-card-2 text-ink">{label}</Badge>
      <p className="mt-1 text-xs text-muted">#{id}</p>
      {shared && <Badge className="mt-1 bg-status-info-bg text-status-info">{t(MSG.shared)}</Badge>}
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
    <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
      <table className="w-full min-w-[56rem] text-left text-sm">
        <caption className="sr-only">{t(MSG.caption)}</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            {[MSG.colType, MSG.colContent, MSG.colSource, MSG.colStatus, MSG.colActions].map((h) => (
              <th key={h.id} scope="col" className={TD}>{t(h)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {abbreviations.map((row) => (
            <tr key={`a-${row.id}`} className="border-t border-line-soft align-top">
              <TypeCell label={dictionaryTypeLabel("abbreviation")} id={row.id} shared={row.shared} />
              <td className={TD}>
                <span className="font-semibold text-ink" data-i18n="user-content">{row.term}</span>
                <span className="text-muted"> → </span>
                {row.expansion
                  ? <span className="text-ink" data-i18n="user-content">{row.expansion}</span>
                  : <em className="text-status-warn">{t(MSG.noMeaning)}</em>}
                {row.note && <p className="mt-1 text-xs text-muted">{t(MSG.example, { note: row.note })}</p>}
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
                    {setLiveTerms(set).map((term) => <Badge wrap key={term} className="bg-card-2 text-ink" data-i18n="user-content">{term}</Badge>)}
                  </div>
                  <p className="mt-1 text-xs text-muted">{t(MSG.equivalent, { n: setLiveTerms(set).length })}</p>
                  {pending.length > 0 && (
                    <p className="mt-1 text-xs text-status-warn">
                      {t(MSG.pendingAdd, { id: set.group_id, terms: pending.map((p) => p.term).join(", ") })}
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
