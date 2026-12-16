/**
 * Khung trang "đầu cố định + vùng cuộn" cho trang có danh sách (spec approval-ux-wave-3 B-1).
 *
 * Từ `lg`: khung cao đúng phần còn lại của màn (`SHELL_PAGE_HEIGHT_CLASS`, cùng công thức với
 * TeachWorkflow), `head` (tiêu đề, ⓘ, tab, bộ lọc, nút thao tác chính) đứng yên, chỉ `children`
 * cuộn ⇒ không có cuộn đôi (`<main>` không còn gì để cuộn). Dưới `lg` trang cuộn bình thường như cũ.
 * Trang không bọc khung này không đổi.
 */
import type { ReactNode } from "react";
import { SHELL_PAGE_HEIGHT_CLASS } from "@/lib/shellLayout";

export function PageFrame({ head, children, className }: { head: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={`flex flex-col ${SHELL_PAGE_HEIGHT_CLASS} lg:overflow-hidden${className ? ` ${className}` : ""}`} data-testid="page-frame">
      <div className="shrink-0" data-testid="page-frame-head">{head}</div>
      <div className="scrollbar-ui min-h-0 flex-1 lg:overflow-y-auto" data-testid="page-frame-body">{children}</div>
    </div>
  );
}
