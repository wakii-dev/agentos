/**
 * R-23 — hiện NHÓM đồng nghĩa (mỗi nhóm MỘT thẻ với mọi thành viên), tách khỏi
 * `DictionaryTab` để giữ ngân sách 300 LOC (rules.md §6.2). Thuần trình bày:
 * nhận các nhóm đã gom sẵn (`groupSynonyms`) và render — KHÔNG đổi hành vi so với
 * khối JSX cũ trong `DictionaryTab`.
 */
import { Badge } from "@/components/ui";
import { ShorthandRowActions } from "@/components/kb/ShorthandRowActions";
import { shorthandStatusLabel } from "@/lib/kbShorthandApi";
import type { KbSynonymGroup } from "@/lib/kbShorthandApi";

export function SynonymGroupList({ groups }: { groups: KbSynonymGroup[] }) {
  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-muted">
        Mỗi nhóm hiểu lẫn nhau theo mọi chiều — hỏi bằng cách gọi nào trong nhóm cũng ra cùng kết quả.
      </p>
      {groups.map((group) => (
        <div key={group.key} className="rounded-2xl border border-line bg-card p-4">
          <div className="flex flex-wrap items-center gap-1.5">
            {group.members.map((m, i) => (
              <span key={m} className="flex items-center gap-1.5">
                {i > 0 && <span className="text-muted" aria-hidden="true">↔</span>}
                <Badge className="bg-card-2 text-ink">{m}</Badge>
              </span>
            ))}
            <span className="ml-auto text-xs text-muted">{group.members.length} cách gọi</span>
          </div>
          <div className="mt-3 flex flex-col divide-y divide-line-soft">
            {group.rows.map((row) => {
              const st = shorthandStatusLabel(row.status);
              return (
                <div key={row.id} className="flex flex-wrap items-start justify-between gap-2 py-2 first:pt-0 last:pb-0">
                  <div className="text-xs">
                    <p className="font-medium text-ink">
                      {row.term}
                      {row.expansion ? <span className="text-muted"> ↔ {row.expansion}</span> : null}
                    </p>
                    <p className="text-muted">
                      #{row.id}
                      {row.shared ? " · dùng chung" : ""}
                      {row.source ? ` · ${row.source}` : ""}
                      {row.source_document_id ? ` · từ văn bản #${row.source_document_id}` : ""}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge className={st.cls}>{st.text}</Badge>
                    <ShorthandRowActions row={row} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
