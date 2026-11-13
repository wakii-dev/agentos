/**
 * Modal có focus-trap tối giản cho các dialog Phiên (rules.md §3.7 P1: overlay phải
 * trap Tab/Shift+Tab, Esc đóng, aria-modal + aria-labelledby). Dùng semantic token.
 * v2 chưa có primitive Sheet/Dialog nên module này là surface chung cho Đổi tên /
 * Chuyển chủ / Thu hồi / Tạo phiên / màn chụp browser.
 */
import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { cn } from "@/lib/format";
import { Button } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  close: { id: "work.sessions.modal.close", defaultMessage: "Đóng", description: "aria-label nút đóng hộp thoại" },
});

/**
 * Các modal đang mở, theo thứ tự mở. Chỉ modal TRÊN CÙNG xử lý Esc/Tab — hộp xem trước mở từ
 * trong phiếu duyệt (spec run-form-inputs-image-preview R-6) không được để Esc đóng luôn phiếu.
 */
const openStack: object[] = [];

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function Modal({
  open,
  onClose,
  title,
  children,
  footer,
  size = "sm",
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "lg" | "xl";
}) {
  const panelRef = useRef<HTMLDivElement | null>(null);
  const titleId = useId();
  // `onClose` qua ref, KHÔNG nằm trong deps của effect focus/trap (TD-0581): người gọi
  // thường truyền closure mới mỗi lần render, và mỗi lần effect chạy lại là một lần
  // cleanup trả focus đi + focus lại phần tử đầu tiên ⇒ ô đang gõ mất focus sau ký tự
  // đầu. Esc vẫn gọi đúng `onClose` mới nhất.
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    const token = {};
    openStack.push(token);
    const panel = panelRef.current;
    const prevActive = document.activeElement as HTMLElement | null;
    const focusables = () => Array.from(panel?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    focusables()[0]?.focus();

    const onKey = (e: KeyboardEvent) => {
      if (openStack[openStack.length - 1] !== token) return;
      if (e.key === "Escape") {
        e.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (e.key !== "Tab") return;
      const items = focusables();
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      openStack.splice(openStack.indexOf(token), 1);
      prevActive?.focus?.();
    };
  }, [open]);

  if (!open) return null;
  // Portal ra `document.body`: một tổ tiên có `transform`/`filter` (vd `.ao-rise` với
  // `animation-fill-mode: both`) biến `position: fixed` thành tương đối với tổ tiên đó ⇒
  // overlay chỉ phủ vùng trang và đầu modal (tiêu đề + nút đóng) bị đẩy khỏi màn hình.
  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className={cn(
          "flex max-h-[90vh] w-full flex-col overflow-hidden rounded-2xl border border-line bg-card shadow-2xl",
          size === "xl" ? "max-w-6xl" : size === "lg" ? "max-w-4xl" : "max-w-md",
        )}
      >
        <div className="flex shrink-0 items-center justify-between gap-4 border-b border-line px-5 py-4">
          <h2 id={titleId} className="text-lg font-semibold text-ink">
            {title}
          </h2>
          <Button variant="ghost" aria-label={t(MSG.close)} onClick={onClose} className="px-2 py-1">
            <X className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>
        <div className="min-h-0 flex-1 scrollbar-ui overflow-auto px-5 py-4">{children}</div>
        {footer && (
          <div className="flex shrink-0 items-center justify-end gap-2 border-t border-line px-5 py-3">
            {footer}
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}
