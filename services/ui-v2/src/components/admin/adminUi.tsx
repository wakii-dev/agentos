/**
 * Primitive dùng chung cho khu vực Quản trị hệ thống (7 màn `/admin/*`).
 *
 * Vì sao có file này: 6 màn đều là "bảng + form sửa", nên phần vỏ (bảng, select
 * có nhãn, checkbox có nhãn, ghi chú đã lưu) lặp ≥2 lần ⇒ tách shared NGAY
 * (rules §6.4 DRY) và giữ mỗi panel dưới ngưỡng 300 LOC (§6.2).
 *
 * Chỉ trình bày — không gọi API, không giữ state nghiệp vụ. Màu qua semantic
 * token, control nào cũng có nhãn (rules §3.7).
 */
import { type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";
import { cn } from "@/lib/format";

/** Vỏ bảng dữ liệu: khung, viền, header. Dòng do caller render (mỗi màn khác nhau). */
export function AdminTable({
  caption, columns, minWidth = "48rem", children,
}: {
  /** Mô tả bảng cho trình đọc màn hình (sr-only). */
  caption: string;
  columns: string[];
  minWidth?: string;
  children: ReactNode;
}) {
  return (
    <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
      <table className="w-full text-left text-sm" style={{ minWidth }}>
        <caption className="sr-only">{caption}</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            {columns.map((c) => (
              <th key={c} scope="col" className="px-4 py-3 font-semibold">{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

/** Ô select theo đúng khuôn `TextInput` (dùng cùng `Field` để có nhãn). */
export function SelectInput({ className, children, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        "min-w-0 max-w-full rounded-xl border border-line-field bg-card px-3 py-2 text-sm text-ink transition duration-200 focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent",
        className,
      )}
      {...props}
    >
      {children}
    </select>
  );
}

/** Checkbox + nhãn gắn bằng `htmlFor` (a11y bắt buộc — rules §3.7). */
export function CheckboxField({
  id, label, hint, className, ...props
}: InputHTMLAttributes<HTMLInputElement> & { id: string; label: ReactNode; hint?: string }) {
  return (
    <div className="flex items-start gap-2">
      <input
        id={id}
        type="checkbox"
        className={cn("mt-0.5 h-4 w-4 shrink-0 rounded border-line text-accent focus:ring-accent", className)}
        {...props}
      />
      <div className="min-w-0">
        <label htmlFor={id} className="text-sm text-ink">{label}</label>
        {hint && <p className="text-xs text-muted">{hint}</p>}
      </div>
    </div>
  );
}

/** Ghi chú "đã lưu" (role=status để trình đọc màn hình thông báo). */
export function SavedNote({ message }: { message: string }) {
  if (!message) return null;
  return (
    <div className="rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
      {message}
    </div>
  );
}

/** Khối "thêm mới" mở/đóng — thay cho modal: không cần bẫy focus, vẫn a11y. */
export function Disclosure({
  id, open, onToggle, openLabel, closeLabel, children,
}: {
  id: string;
  open: boolean;
  onToggle: () => void;
  openLabel: string;
  closeLabel: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-3">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        aria-controls={id}
        className="self-start rounded-xl px-3 py-1.5 text-sm font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        {open ? closeLabel : openLabel}
      </button>
      {open && <div id={id}>{children}</div>}
    </div>
  );
}
