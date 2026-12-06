/**
 * Bảng FAQ NHÓM THEO VĂN BẢN GỐC (spec kb-doc-faq-lifecycle R-50, mockup §7 `faqBody`):
 * dòng nhóm có mã + tên văn bản, badge tra cứu, số FAQ, "+ Thêm FAQ vào văn bản này",
 * thu gọn / mở. Hàng dùng `FaqListRow` (duyệt nhanh giữ trên danh sách).
 */
import { useState } from "react";
import { Badge, Button } from "@/components/ui";
import type { KbFaq } from "@/lib/kbFaqTypes";
import type { FaqDocGroup } from "@/lib/kbFaqFilters";
import type { FaqRoleLabels } from "@/lib/kbFaqLabels";
import { FaqListRow } from "@/components/kb/FaqListRow";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  caption: { id: "kb.faq-group-table.caption", defaultMessage: "Danh sách FAQ nhóm theo văn bản gốc", description: "Caption ẩn của bảng FAQ" },
  colQa: { id: "kb.faq-group-table.col-qa", defaultMessage: "Câu hỏi / đáp án", description: "Tiêu đề cột" },
  colOrigin: { id: "kb.faq-group-table.col-origin", defaultMessage: "Nguồn sinh", description: "Tiêu đề cột" },
  colStatus: { id: "kb.faq-group-table.col-status", defaultMessage: "Trạng thái", description: "Tiêu đề cột" },
  colUpdated: { id: "kb.faq-group-table.col-updated", defaultMessage: "Cập nhật", description: "Tiêu đề cột" },
  colActions: { id: "kb.faq-group-table.col-actions", defaultMessage: "Thao tác", description: "Tiêu đề cột" },
  collapse: { id: "kb.faq-group-table.collapse", defaultMessage: "Thu gọn {name}", description: "aria-label nút thu gọn nhóm; {name} = mã hoặc tên văn bản" },
  expand: { id: "kb.faq-group-table.expand", defaultMessage: "Mở {name}", description: "aria-label nút mở nhóm; {name} = mã hoặc tên văn bản" },
  serving: { id: "kb.faq-group-table.serving", defaultMessage: "● Đang tra cứu", description: "Badge: văn bản đang dùng để trả lời" },
  notServing: { id: "kb.faq-group-table.not-serving", defaultMessage: "Chưa tra cứu", description: "Badge: văn bản chưa dùng để trả lời" },
  count: { id: "kb.faq-group-table.count", defaultMessage: "{n} FAQ", description: "Số FAQ trong nhóm; {n} = số" },
  addAria: { id: "kb.faq-group-table.add-aria", defaultMessage: "Thêm FAQ vào văn bản {name}", description: "aria-label nút thêm FAQ; {name} = mã · tên văn bản" },
  add: { id: "kb.faq-group-table.add", defaultMessage: "+ Thêm FAQ vào văn bản này", description: "Nút thêm FAQ vào văn bản của nhóm" },
  importAria: { id: "kb.faq-group-table.import-aria", defaultMessage: "Nhập FAQ từ tệp vào văn bản {name}", description: "aria-label nút nhập FAQ từ tệp; {name} = mã · tên văn bản" },
  importFile: { id: "kb.faq-group-table.import-file", defaultMessage: "Nhập từ tệp", description: "Nút nhập FAQ từ tệp vào văn bản của nhóm" },
});

const TOGGLE_CLS = "rounded-lg px-1 text-muted hover:text-ink focus:outline-none " +
  "focus-visible:ring-2 focus-visible:ring-accent";

export function FaqGroupTable({ groups, labelsFor, canAdd, onAdd, onImport, onEdit, onHistory }: {
  groups: FaqDocGroup[];
  /** Nhãn vai theo phòng ban của nhóm (R-27). */
  labelsFor: (department: string | null) => FaqRoleLabels;
  /** Người xem thêm được FAQ (không phải Quản trị chỉ xem) — server vẫn là chốt. */
  canAdd: boolean;
  onAdd: (documentId: number) => void;
  /** Nhập FAQ từ tệp vào văn bản của nhóm (spec kb-faq-excel-import R-9). */
  onImport: (documentId: number) => void;
  onEdit: (faqId: number, row: KbFaq) => void;
  onHistory: (faqId: number, code: string) => void;
}) {
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const toggle = (key: string) => setCollapsed((prev) => {
    const next = new Set(prev);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  });

  return (
    <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line" data-testid="faq-table">
      <table className="w-full min-w-[60rem] text-left text-sm">
        <caption className="sr-only">{t(MSG.caption)}</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            <th scope="col" className="w-[44%] px-4 py-3">{t(MSG.colQa)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colOrigin)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colStatus)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colUpdated)}</th>
            <th scope="col" className="px-4 py-3">{t(MSG.colActions)}</th>
          </tr>
        </thead>
        {groups.map((g) => {
          const open = !collapsed.has(g.key);
          const name = [g.code, g.title].filter(Boolean).join(" · ");
          return (
            <tbody key={g.key} data-testid={`faq-group-${g.key}`}>
              <tr className="border-t border-line bg-card-2">
                <td colSpan={5} className="px-4 py-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <button type="button" className={TOGGLE_CLS} aria-expanded={open}
                      aria-label={t(open ? MSG.collapse : MSG.expand, { name: g.code || g.title })}
                      onClick={() => toggle(g.key)}>
                      {open ? "▾" : "▸"}
                    </button>
                    {g.code && <span className="font-mono text-xs text-muted">{g.code}</span>}
                    <span className="font-medium text-ink" data-i18n="user-content">{g.title}</span>
                    {g.documentId != null && (g.serving
                      ? <Badge className="bg-status-ok-bg text-status-ok">{t(MSG.serving)}</Badge>
                      : <Badge className="bg-line-soft text-muted">{t(MSG.notServing)}</Badge>)}
                    <span className="ml-auto text-xs text-muted">{t(MSG.count, { n: g.rows.length })}</span>
                    {canAdd && g.documentId != null && !g.terminal && (
                      <Button variant="ghost" className="px-2 py-1 text-xs"
                        aria-label={t(MSG.addAria, { name })}
                        onClick={() => onAdd(g.documentId as number)}>
                        {t(MSG.add)}
                      </Button>
                    )}
                    {canAdd && g.documentId != null && !g.terminal && (
                      <Button variant="ghost" className="px-2 py-1 text-xs"
                        aria-label={t(MSG.importAria, { name })}
                        onClick={() => onImport(g.documentId as number)}>
                        {t(MSG.importFile)}
                      </Button>
                    )}
                  </div>
                </td>
              </tr>
              {open && g.rows.map((row) => (
                <FaqListRow key={row.id} row={row} labels={labelsFor(row.department_slug ?? g.departmentSlug)}
                  onEdit={onEdit} onHistory={onHistory} />
              ))}
            </tbody>
          );
        })}
      </table>
    </div>
  );
}
