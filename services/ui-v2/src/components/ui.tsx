/** Bộ UI primitive tối giản cho UI-V2 — semantic token, a11y (rules.md §3.7). */
import { type ButtonHTMLAttributes, type ComponentProps, type ReactNode } from "react";
import { Loader2, Sparkles } from "lucide-react";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  loading: { id: "shell.ui.loading", defaultMessage: "Đang tải…", description: "Chữ mặc định của Spinner khi không truyền label" },
  required: { id: "shell.ui.required", defaultMessage: "(bắt buộc)", description: "Chữ chỉ cho trình đọc màn hình sau nhãn ô bắt buộc" },
});

export function Button({
  variant = "primary", className, children, style, ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" }) {
  const base =
    "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl px-4 py-2 text-sm font-semibold transition duration-200 active:scale-[0.98] disabled:opacity-50 disabled:pointer-events-none focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
  const variants = {
    primary: "bg-gradient-ai text-on-ai glow-ai hover:-translate-y-px hover:glow-ai-strong",
    ghost: "bg-card text-ink border border-line shadow-sm hover:bg-card-2 hover:border-accent/35",
    danger: "bg-status-err-bg text-status-err hover:opacity-90",
  } as const;
  return (
    <button className={cn(base, variants[variant], className)} style={style} {...props}>
      {children}
    </button>
  );
}

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <div className={cn("rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)] transition duration-200", className)}>
      {children}
    </div>
  );
}

/**
 * Viên nhãn trạng thái: MỘT dòng (`whitespace-nowrap`) để cột bảng hẹp không bẻ "Đang hoạt động" thành
 * 3 dòng (#1681). Nội dung dài hoặc do người dùng/máy chủ quyết định (câu, lý do, tên cột, mã công cụ)
 * thì truyền `wrap`: được xuống dòng và bẻ cả chuỗi không có khoảng trắng, không đẩy tràn khung ở mobile.
 */
export function Badge({ className, children, wrap = false, ...rest }: ComponentProps<"span"> & { wrap?: boolean }) {
  return (
    <span
      className={cn(
        "inline-block rounded-full px-2.5 py-0.5 text-xs font-semibold",
        wrap ? "max-w-full whitespace-normal break-words [overflow-wrap:anywhere]" : "whitespace-nowrap",
        className,
      )}
      // data-* (vd data-i18n="user-content"), aria-*, title… phải xuống DOM — trước đây bị bỏ âm thầm (#1696).
      {...rest}
    >
      {children}
    </span>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-muted" role="status" aria-live="polite">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
      <span className="text-sm">{label ?? t(MSG.loading)}</span>
    </div>
  );
}

/**
 * Dấu ô bắt buộc: sao đỏ (token `text-status-err`) chỉ để nhìn — `aria-hidden` — và chữ
 * "(bắt buộc)" chỉ cho trình đọc màn hình. Một chỗ cho mọi form (thẻ chat, phiếu duyệt).
 */
export function RequiredMark() {
  return (
    <>
      <span aria-hidden="true" className="text-status-err"> *</span>
      <span className="sr-only"> {t(MSG.required)}</span>
    </>
  );
}

export function Field({
  label, id, children, hint, required,
}: { label: string; id: string; children: ReactNode; hint?: string; required?: boolean }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium text-ink">
        {label}
        {required && <RequiredMark />}
      </label>
      {children}
      {hint && <p className="text-xs text-muted">{hint}</p>}
    </div>
  );
}

/** `ComponentProps` (React 19) để nhận `ref` như prop thường — không cần forwardRef. */
export function TextInput({ className, ...props }: ComponentProps<"input">) {
  return (
    <input
      className={cn(
        "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition duration-200 placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent focus-visible:shadow-[var(--glow-ai)]",
        className,
      )}
      {...props}
    />
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="flex flex-col items-center rounded-2xl border border-dashed border-line bg-card-2 px-6 py-16 text-center">
      <div className="grid h-12 w-12 place-items-center rounded-2xl bg-accent/10 text-accent">
        <Sparkles className="h-6 w-6" aria-hidden="true" />
      </div>
      <p className="mt-4 text-base font-semibold text-ink">{title}</p>
      {hint && <p className="mt-1 max-w-sm text-sm leading-6 text-muted">{hint}</p>}
    </div>
  );
}

/** `titleIsUserContent` / `descIsUserContent`: the text is a name/description the user typed
 * (template, workflow, digital worker) — tagged `data-i18n="user-content"` so it is not judged
 * as untranslated copy in English mode. */
export function PageHeader({ title, desc, actions, titleIsUserContent, descIsUserContent }: {
  title: string; desc?: string; actions?: ReactNode; titleIsUserContent?: boolean; descIsUserContent?: boolean;
}) {
  return (
    <div className="mb-7 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
      <div>
        <h1 className="text-3xl font-semibold tracking-[-0.025em] text-ink" data-i18n={titleIsUserContent ? "user-content" : undefined}>{title}</h1>
        {desc && <p className="mt-2 max-w-2xl text-base leading-6 text-muted" data-i18n={descIsUserContent ? "user-content" : undefined}>{desc}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

export function ErrorNote({ message }: { message: string }) {
  return (
    <div className="rounded-xl bg-status-err-bg px-4 py-3 text-sm text-status-err break-words [overflow-wrap:anywhere]" role="alert">
      {message}
    </div>
  );
}

export { DatePicker, type DatePickerProps } from "./DatePicker";
