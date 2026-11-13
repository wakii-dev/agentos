/**
 * Danh sách văn bản PHẲNG của tab Văn bản v2 (spec kb-doc-faq-lifecycle R-49): một dòng một
 * văn bản, không còn cây FAQ (FAQ nhóm theo văn bản nằm ở tab FAQ, R-50). Presentational —
 * dữ liệu do `DocumentsTab` cấp.
 */
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import type { DocView } from "@/lib/kbDocLabels";
import { EmptyState } from "@/components/ui";
import { DocListRow } from "@/components/kb/DocListRow";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  colDoc: { id: "kb.doc-list-table.col-doc", defaultMessage: "Văn bản", description: "Tiêu đề cột" },
  colStatus: { id: "kb.doc-list-table.col-status", defaultMessage: "Trạng thái", description: "Tiêu đề cột" },
  colCategory: { id: "kb.doc-list-table.col-category", defaultMessage: "Danh mục", description: "Tiêu đề cột" },
  colScope: { id: "kb.doc-list-table.col-scope", defaultMessage: "Phạm vi áp dụng", description: "Tiêu đề cột" },
  colEffective: { id: "kb.doc-list-table.col-effective", defaultMessage: "Hiệu lực", description: "Tiêu đề cột" },
  colAccess: { id: "kb.doc-list-table.col-access", defaultMessage: "Quyền xem", description: "Tiêu đề cột" },
  emptyTitle: { id: "kb.doc-list-table.empty-title", defaultMessage: "Không có văn bản khớp bộ lọc", description: "Rỗng" },
  emptyHint: { id: "kb.doc-list-table.empty-hint", defaultMessage: "Bỏ bớt bộ lọc, hoặc tải văn bản lên.", description: "Rỗng" },
  caption: { id: "kb.doc-list-table.caption", defaultMessage: "Danh sách văn bản", description: "Caption" },
  colActions: { id: "kb.doc-list-table.col-actions", defaultMessage: "Thao tác", description: "Tiêu đề cột" },
});

const HEADERS = [MSG.colDoc, MSG.colStatus, MSG.colCategory, MSG.colScope, MSG.colEffective, MSG.colAccess];

export function DocListTable({ docs, focusId, onOpen }: {
  docs: KbLifecycleDocument[];
  focusId?: number | null;
  onOpen: (documentId: number, view?: DocView) => void;
}) {
  if (docs.length === 0) {
    return <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />;
  }
  return (
    <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line" data-testid="doc-list">
      <table className="w-full min-w-[64rem] text-left text-sm">
        <caption className="sr-only">{t(MSG.caption)}</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            {HEADERS.map((h) => <th key={h.id} scope="col" className="px-3 py-3">{t(h)}</th>)}
            <th scope="col" className="px-3 py-3 text-right">{t(MSG.colActions)}</th>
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
