/**
 * Cây "Văn bản → FAQ" (spec kb-doc-faq-lifecycle R-20 · mục 10 tài liệu nghiệp vụ).
 *
 * Presentational: dữ liệu (văn bản, FAQ của văn bản đang mở, bộ lọc) do `DocumentsTab`
 * cấp. Trạng thái / mã / số đếm là của SERVER (`review_state`, `display_code`,
 * `faq_counts`). Dòng FAQ dùng CHUNG nút với tab FAQ (`FaqRowActions`, tập nút =
 * `allowed_actions`) và cùng mảnh hiển thị (`DocTreeFaqBits`).
 */
import type { KbFaq } from "@/lib/kbFaqTypes";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import { faqCodeOf } from "@/lib/kbFaqLabels";
import { EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { Linkify } from "@/components/kb/Linkify";
import { DocTreeDocRow } from "@/components/kb/DocTreeDocRow";
import { FaqRowFlags, FaqRowOutcome, FaqStateBadge } from "@/components/kb/DocTreeFaqBits";
import { FaqRowActions } from "@/components/kb/FaqRowActions";
import {
  faqFilterActive, faqMatches, needsMyApproval, type DocFaqs, type DocTreeFilter,
} from "@/components/kb/DocTreeState";

export interface DocTreeProps {
  docs: KbLifecycleDocument[];
  faqsOf: (documentId: number) => DocFaqs | undefined;
  filter: DocTreeFilter;
  /** Văn bản được mở thẳng qua `?doc=` — tô nổi + cuộn tới. */
  focusId?: number | null;
  expanded: Set<number>;
  onToggle: (documentId: number) => void;
  onOpenDoc: (documentId: number) => void;
  onAddFaq: (documentId: number) => void;
  onEdit: (faqId: number, row: KbFaq) => void;
  onHistory: (row: KbFaq, code: string) => void;
}

function FaqRow({ row, onEdit, onHistory }: {
  row: KbFaq; onEdit: DocTreeProps["onEdit"]; onHistory: DocTreeProps["onHistory"];
}) {
  const code = faqCodeOf(row);
  return (
    <tr className={`border-t border-line-soft align-top ${needsMyApproval(row) ? "bg-status-info-bg/40" : "bg-card-2"}`}
      data-testid={`tree-faq-row-${row.id}`}>
      <td />
      <td className="px-3 py-2">
        <p className="font-mono text-xs text-muted">{code}</p>
        <button type="button" onClick={() => onHistory(row, code)}
          className="text-left text-sm font-medium text-ink hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          aria-label={`Xem chi tiết và lịch sử ${code}`} data-testid={`faq-history-${row.id}`}>
          {row.question}
        </button>
        <p className="mt-1 line-clamp-2 text-xs text-muted"><Linkify text={row.answer} /></p>
      </td>
      <td className="px-3 py-2">
        <FaqStateBadge row={row} />
        <span className="ml-1 text-xs text-muted">bản {row.revision}</span>
      </td>
      <td className="px-3 py-2"><FaqRowFlags row={row} /></td>
      <td colSpan={2} className="px-3 py-2"><FaqRowOutcome row={row} /></td>
      <td className="px-3 py-2">
        <FaqRowActions row={row} code={code} onEdit={onEdit} />
      </td>
    </tr>
  );
}

export function DocTree(p: DocTreeProps) {
  const autoOpen = faqFilterActive(p.filter);
  if (p.docs.length === 0) {
    return <EmptyState title="Không có văn bản nào khớp bộ lọc"
      hint="Bỏ bớt bộ lọc, bỏ “Ẩn văn bản ở trạng thái cuối”, hoặc tải văn bản lên." />;
  }
  return (
    <div className="overflow-x-auto rounded-2xl border border-line" data-testid="doc-tree">
      <table className="w-full min-w-[72rem] text-left text-sm">
        <caption className="sr-only">Danh sách văn bản và FAQ</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            <th scope="col" className="w-8 px-2 py-3"><span className="sr-only">Mở rộng</span></th>
            <th scope="col" className="px-3 py-3">Văn bản / FAQ</th>
            <th scope="col" className="px-3 py-3">Trạng thái</th>
            <th scope="col" className="px-3 py-3">Tra cứu · nguồn</th>
            <th scope="col" className="px-3 py-3">Hiệu lực</th>
            <th scope="col" className="px-3 py-3">FAQ theo trạng thái</th>
            <th scope="col" className="px-3 py-3 text-right">Thao tác</th>
          </tr>
        </thead>
        {p.docs.map((doc) => {
          const faqs = p.faqsOf(doc.id);
          const rows = faqs?.rows ?? [];
          const open = autoOpen || p.expanded.has(doc.id);
          const shown = autoOpen ? rows.filter((r) => faqMatches(r, p.filter)) : rows;
          return (
            <tbody key={doc.id}>
              <DocTreeDocRow doc={doc} faqs={faqs} focused={p.focusId === doc.id}
                expanded={open} onToggle={() => p.onToggle(doc.id)} onOpen={() => p.onOpenDoc(doc.id)}
                onAddFaq={() => p.onAddFaq(doc.id)} />
              {open && faqs?.loading && (
                <tr><td /><td colSpan={6} className="px-3 py-2"><Spinner label="Đang tải FAQ…" /></td></tr>
              )}
              {open && !!faqs?.error && (
                <tr><td /><td colSpan={6} className="px-3 py-2">
                  <ErrorNote message="Không tải được FAQ của văn bản này." />
                </td></tr>
              )}
              {open && faqs && !faqs.loading && !faqs.error && shown.length === 0 && (
                <tr><td /><td colSpan={6} className="px-3 py-2 text-xs text-muted">
                  {doc.lifecycle_status === "ocr_review"
                    ? "Chưa có FAQ — AI sinh FAQ sau khi duyệt OCR." : "Chưa có FAQ."}
                </td></tr>
              )}
              {open && shown.map((row) => (
                <FaqRow key={row.id} row={row} onEdit={p.onEdit} onHistory={p.onHistory} />
              ))}
            </tbody>
          );
        })}
      </table>
    </div>
  );
}
