/**
 * Danh sách văn bản PHẲNG của tab Văn bản v2 (spec kb-doc-faq-lifecycle R-49): một dòng một
 * văn bản, không còn cây FAQ (FAQ nhóm theo văn bản nằm ở tab FAQ, R-50). Presentational —
 * dữ liệu do `DocumentsTab` cấp.
 */
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import type { DocView } from "@/lib/kbDocLabels";
import { EmptyState } from "@/components/ui";
import { DocListRow } from "@/components/kb/DocListRow";

const HEADERS = ["Văn bản", "Trạng thái", "Danh mục", "Phạm vi áp dụng", "Hiệu lực", "Quyền xem"];

export function DocListTable({ docs, focusId, onOpen }: {
  docs: KbLifecycleDocument[];
  focusId?: number | null;
  onOpen: (documentId: number, view?: DocView) => void;
}) {
  if (docs.length === 0) {
    return <EmptyState title="Không có văn bản khớp bộ lọc" hint="Bỏ bớt bộ lọc, hoặc tải văn bản lên." />;
  }
  return (
    <div className="overflow-x-auto rounded-2xl border border-line" data-testid="doc-list">
      <table className="w-full min-w-[64rem] text-left text-sm">
        <caption className="sr-only">Danh sách văn bản</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            {HEADERS.map((h) => <th key={h} scope="col" className="px-3 py-3">{h}</th>)}
            <th scope="col" className="px-3 py-3 text-right">Thao tác</th>
          </tr>
        </thead>
        <tbody>
          {docs.map((d) => (
            <DocListRow key={d.id} doc={d} focused={focusId === d.id} onOpen={(view) => onOpen(d.id, view)} />
          ))}
        </tbody>
      </table>
    </div>
  );
}
