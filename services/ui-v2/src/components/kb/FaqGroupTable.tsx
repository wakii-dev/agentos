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

const TOGGLE_CLS = "rounded-lg px-1 text-muted hover:text-ink focus:outline-none " +
  "focus-visible:ring-2 focus-visible:ring-accent";

export function FaqGroupTable({ groups, labelsFor, canAdd, onAdd, onEdit, onHistory }: {
  groups: FaqDocGroup[];
  /** Nhãn vai theo phòng ban của nhóm (R-27). */
  labelsFor: (department: string | null) => FaqRoleLabels;
  /** Người xem thêm được FAQ (không phải Quản trị chỉ xem) — server vẫn là chốt. */
  canAdd: boolean;
  onAdd: (documentId: number) => void;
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
    <div className="overflow-x-auto rounded-2xl border border-line" data-testid="faq-table">
      <table className="w-full min-w-[60rem] text-left text-sm">
        <caption className="sr-only">Danh sách FAQ nhóm theo văn bản gốc</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            <th scope="col" className="w-[44%] px-4 py-3">Câu hỏi / đáp án</th>
            <th scope="col" className="px-4 py-3">Nguồn sinh</th>
            <th scope="col" className="px-4 py-3">Trạng thái</th>
            <th scope="col" className="px-4 py-3">Cập nhật</th>
            <th scope="col" className="px-4 py-3">Thao tác</th>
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
                      aria-label={`${open ? "Thu gọn" : "Mở"} ${g.code || g.title}`}
                      onClick={() => toggle(g.key)}>
                      {open ? "▾" : "▸"}
                    </button>
                    {g.code && <span className="font-mono text-xs text-muted">{g.code}</span>}
                    <span className="font-medium text-ink">{g.title}</span>
                    {g.documentId != null && (g.serving
                      ? <Badge className="bg-status-ok-bg text-status-ok">● Đang tra cứu</Badge>
                      : <Badge className="bg-line-soft text-muted">Chưa tra cứu</Badge>)}
                    <span className="ml-auto text-xs text-muted">{g.rows.length} FAQ</span>
                    {canAdd && g.documentId != null && !g.terminal && (
                      <Button variant="ghost" className="px-2 py-1 text-xs"
                        aria-label={`Thêm FAQ vào văn bản ${name}`}
                        onClick={() => onAdd(g.documentId as number)}>
                        + Thêm FAQ vào văn bản này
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
