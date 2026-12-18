/**
 * Con số bấm được + tooltip của tab "Tổng quan" (spec insights-ticket-dashboard R-3, R-11): một `<button>` có
 * `aria-label` đủ nghĩa; rê chuột HOẶC focus bằng bàn phím là hiện tooltip, Esc ẩn. Vùng bấm tối thiểu 24px kể
 * cả đoạn thanh chỉ có 2 ticket — ngoại lệ có chủ đích (§Design 5b): cột của biểu đồ nhắc kỳ dài truyền
 * `min-w-0 min-h-0` qua `className` (cn = twMerge, lớp truyền vào thắng) để hẹp hơn 24px mà vẫn liền nhau.
 * Tooltip portal ra `document.body` với `position: fixed` theo toạ độ của nút,
 * nên không bị `overflow` của thẻ cha cắt (cùng lý do portal như `sessions/Modal.tsx`).
 */
import { useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/format";

const GAP = 6;
/** Nửa bề rộng tối đa của tooltip (`max-w-xs` = 320px) — giữ tooltip trong khung nhìn. */
const HALF_WIDTH = 160;
/** Thấp hơn mức này thì tooltip lật xuống dưới nút (không bị mép trên cắt). */
const FLIP_BELOW = 72;

interface TipPos {
  left: number;
  top: number;
  below: boolean;
}

function placeOf(el: HTMLElement | null): TipPos {
  const r = el?.getBoundingClientRect();
  if (!r) return { left: 0, top: 0, below: false };
  const vw = typeof window === "undefined" ? 0 : window.innerWidth;
  const center = r.left + r.width / 2;
  const left = vw > HALF_WIDTH * 2 ? Math.min(Math.max(center, HALF_WIDTH), vw - HALF_WIDTH) : center;
  const below = r.top < FLIP_BELOW;
  return { left, top: below ? r.bottom + GAP : r.top - GAP, below };
}

export function HoverTip({ tip, label, onClick, className, style, children, testId }: {
  /** Nội dung tooltip: tên · số chính xác · tỉ lệ hoặc kỳ trước. */
  tip: ReactNode;
  /** `aria-label` đủ nghĩa (người dùng trình đọc màn hình không thấy tooltip). */
  label: string;
  onClick: () => void;
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
  testId?: string;
}) {
  const ref = useRef<HTMLButtonElement | null>(null);
  const tipId = useId();
  const [pos, setPos] = useState<TipPos | null>(null);
  const show = () => setPos(placeOf(ref.current));
  const hide = () => setPos(null);

  // Esc ẩn tooltip dù focus đang ở đâu (rê chuột không chuyển focus vào nút).
  useEffect(() => {
    if (!pos) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setPos(null);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [pos]);

  return (
    <>
      <button
        ref={ref}
        type="button"
        aria-label={label}
        aria-describedby={pos ? tipId : undefined}
        data-testid={testId}
        onMouseEnter={show}
        onMouseLeave={hide}
        onFocus={show}
        onBlur={hide}
        onClick={onClick}
        style={style}
        className={cn(
          "min-h-6 min-w-6 cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-1",
          className,
        )}
      >
        {children}
      </button>
      {pos &&
        createPortal(
          <div
            id={tipId}
            role="tooltip"
            className={cn(
              "pointer-events-none fixed z-[60] w-max max-w-xs -translate-x-1/2 rounded-lg bg-ink px-2.5 py-1.5 text-xs text-card shadow-[var(--shadow-float)]",
              !pos.below && "-translate-y-full",
            )}
            style={{ left: pos.left, top: pos.top }}
          >
            {tip}
          </div>,
          document.body,
        )}
    </>
  );
}
