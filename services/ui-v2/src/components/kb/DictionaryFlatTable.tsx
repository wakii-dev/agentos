/**
 * Bảng phẳng cho chế độ "cả hai loại"/"viết tắt" (gom nhóm không áp dụng cho viết
 * tắt — nó THAY từ, không phải quan hệ tương đương). Tách khỏi `DictionaryTab` để
 * giữ ngân sách 300 LOC (rules.md §6.2); thuần trình bày, KHÔNG đổi hành vi.
 */
import { Badge } from "@/components/ui";
import { Linkify } from "@/components/kb/Linkify";
import { ShorthandRowActions } from "@/components/kb/ShorthandRowActions";
import { shorthandKindLabel, shorthandStatusLabel } from "@/lib/kbShorthandApi";
import type { KbShorthand } from "@/lib/kbShorthandTypes";

export function DictionaryFlatTable({ rows }: { rows: KbShorthand[] }) {
  return (
    <div className="overflow-x-auto rounded-2xl border border-line">
      <table className="w-full min-w-[56rem] text-left text-sm">
        <caption className="sr-only">Từ điển cách gọi của nhân viên</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            <th scope="col" className="px-4 py-3">Từ nhân viên gõ</th>
            <th scope="col" className="px-4 py-3">Nghĩa đầy đủ</th>
            <th scope="col" className="px-4 py-3">Loại</th>
            <th scope="col" className="px-4 py-3">Trạng thái</th>
            <th scope="col" className="px-4 py-3">Thao tác</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const st = shorthandStatusLabel(row.status);
            return (
              <tr key={row.id} className="border-t border-line-soft align-top">
                <td className="px-4 py-3">
                  <p className="font-medium text-ink">{row.term}</p>
                  <p className="text-xs text-muted">
                    #{row.id}
                    {row.shared ? " · dùng chung" : ""}
                    {row.source ? ` · ${row.source}` : ""}
                    {/* R-27: đề xuất đến TỪ ĐÂU — người duyệt mở đúng văn bản để kiểm. */}
                    {row.source_document_id ? ` · từ văn bản #${row.source_document_id}` : ""}
                  </p>
                </td>
                <td className="px-4 py-3 text-xs">
                  <p className="text-ink">
                    {row.expansion || <span className="text-status-warn">(chưa có nghĩa)</span>}
                  </p>
                  {row.note && (
                    <p className="mt-1 text-muted">
                      Ví dụ: <Linkify text={row.note} />
                    </p>
                  )}
                </td>
                <td className="px-4 py-3">
                  <Badge className="bg-card-2 text-ink">{shorthandKindLabel(row.kind)}</Badge>
                </td>
                <td className="px-4 py-3">
                  <Badge className={st.cls}>{st.text}</Badge>
                </td>
                <td className="px-4 py-3"><ShorthandRowActions row={row} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
