/**
 * Vỏ chung của các menu trong thanh lọc phiếu duyệt (spec approvals-filter-v2 R-1, R-7, AD-8): một nút +
 * panel neo ngay dưới nút. Mẫu "disclosure" của APG: KHÔNG focus-trap; Esc đóng và trả focus về nút;
 * mousedown ngoài hoặc Tab ra khỏi menu cũng đóng. Người gọi giữ `open` (để chỉ một menu mở cùng lúc).
 */
import { useEffect, useId, useRef, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/format";

const FOCUSABLE = 'input:not([disabled]), button:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function FilterMenu({ buttonId, label, title, panelLabel, active, open, onOpenChange, align = "left", children }: {
  buttonId: string;
  /** Chữ trên nút (đã gồm số lượng khi đang lọc). */
  label: string;
  /** Tooltip của nút (vd nhãn khoảng ngày đang lọc). */
  title?: string;
  /** Tên (aria-label) của panel. */
  panelLabel: string;
  /** Nhóm đang có lọc ⇒ đổi kiểu (viền + nền + chữ đậm, không chỉ màu). */
  active: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  align?: "left" | "right";
  children: ReactNode;
}) {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const panelId = `${useId()}-panel`;
  const close = (restoreFocus: boolean) => {
    onOpenChange(false);
    if (restoreFocus) document.getElementById(buttonId)?.focus();
  };
  // `close` qua ref: closure mới mỗi lần render không được làm effect listener dựng lại.
  const closeRef = useRef(close);
  useEffect(() => {
    closeRef.current = close;
  });

  useEffect(() => {
    if (!open) return undefined;
    panelRef(wrapRef.current)?.querySelector<HTMLElement>(FOCUSABLE)?.focus();
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) closeRef.current(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  return (
    <div
      ref={wrapRef}
      className="relative"
      onKeyDown={(e) => {
        // Esc đã được con xử lý (ô tìm còn chữ, lịch đang mở) thì không đóng menu.
        if (open && e.key === "Escape" && !e.defaultPrevented) {
          e.stopPropagation();
          close(true);
        }
      }}
      onBlur={(e) => {
        // Chỉ đóng khi focus chuyển sang phần tử NẰM NGOÀI menu; relatedTarget null (bấm vùng trống,
        // đổi cửa sổ) để mousedown ngoài lo.
        const next = e.relatedTarget as Node | null;
        if (open && next && !wrapRef.current?.contains(next)) onOpenChange(false);
      }}
    >
      <button
        id={buttonId}
        type="button"
        title={title}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => onOpenChange(!open)}
        className={cn(
          "inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-sm transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
          active
            ? "border-accent bg-accent/10 font-semibold text-accent"
            : "border-line bg-card font-medium text-ink hover:bg-card-2",
        )}
      >
        {label}
        <ChevronDown className={cn("h-4 w-4 transition", open && "rotate-180")} aria-hidden="true" />
      </button>
      {open && (
        <div
          id={panelId}
          role="dialog"
          aria-label={panelLabel}
          className={cn(
            "absolute top-full z-30 mt-2 flex w-72 max-w-[calc(100vw-2rem)] flex-col gap-3 rounded-2xl border border-line bg-card p-3 shadow-[var(--shadow-float)]",
            align === "right" ? "right-0" : "left-0",
          )}
        >
          {children}
        </div>
      )}
    </div>
  );
}

/** Panel là phần tử `role="dialog"` con của vỏ (nút đứng trước nó). */
function panelRef(wrap: HTMLElement | null): HTMLElement | null {
  return wrap?.querySelector<HTMLElement>('[role="dialog"]') ?? null;
}
