/**
 * Thanh kéo bề rộng cột bên của RAI Cowork (spec cowork-teach-ux R-1).
 *
 * Tách khỏi `CoworkApp` để giữ file đó dưới ngân sách .tsx. Bề rộng do người dùng
 * kéo được nhớ qua `localStorage` (key `cowork.asideWidth`), kẹp trong [min,max].
 */
import { type KeyboardEvent as ReactKeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";

/** Khoá localStorage lưu bề rộng cột bên người dùng đã kéo. */
export const ASIDE_WIDTH_KEY = "cowork.asideWidth";
/** Vừa đủ cho năm thẻ ("Lượt chạy" chỉ hiện khi đang theo dõi một lượt) trên MỘT dòng (#3306). */
const ASIDE_WIDTH_MIN = 352;
const ASIDE_WIDTH_DEFAULT = ASIDE_WIDTH_MIN;
const ASIDE_WIDTH_MAX = 640;

/** Kẹp bề rộng vào [min,max]; giá trị không hợp lệ → mặc định. */
export function clampAsideWidth(px: number): number {
  if (!Number.isFinite(px)) return ASIDE_WIDTH_DEFAULT;
  return Math.min(ASIDE_WIDTH_MAX, Math.max(ASIDE_WIDTH_MIN, Math.round(px)));
}

/**
 * Bề rộng vẽ ra trong cửa sổ rộng `windowWidth`: tối đa 42%, để bề rộng đã kéo trên màn hình
 * lớn không chiếm hết chỗ chat. Bề rộng người dùng chọn vẫn được nhớ nguyên.
 */
export function fitAsideWidth(px: number, windowWidth: number): number {
  return Math.min(clampAsideWidth(px), Math.max(ASIDE_WIDTH_MIN, Math.round(windowWidth * 0.42)));
}

/** Đọc bề rộng đã lưu; không có / lỗi storage → mặc định. */
export function readAsideWidth(): number {
  try {
    const raw = localStorage.getItem(ASIDE_WIDTH_KEY);
    return raw ? clampAsideWidth(Number(raw)) : ASIDE_WIDTH_DEFAULT;
  } catch {
    return ASIDE_WIDTH_DEFAULT;
  }
}

/**
 * Thanh kéo giữa cột chat và cột bên. Kéo bằng chuột/cảm ứng để đổi bề rộng cột
 * bên; phím mũi tên trái/phải để chỉnh bằng bàn phím (a11y). Cột bên ở bên PHẢI,
 * nên kéo sang phải = thu hẹp cột bên (mở rộng chat).
 */
export function ChatAsideSplitter({ width, onWidth }: { width: number; onWidth: (px: number) => void }) {
  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startX = e.clientX;
    const startWidth = width;
    const move = (ev: PointerEvent) => onWidth(clampAsideWidth(startWidth - (ev.clientX - startX)));
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const onKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      onWidth(clampAsideWidth(width + 24));
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      onWidth(clampAsideWidth(width - 24));
    }
  };
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Kéo để đổi độ rộng cột bên"
      tabIndex={0}
      data-testid="chat-aside-splitter"
      onPointerDown={onPointerDown}
      onKeyDown={onKeyDown}
      className="mx-1 w-1.5 shrink-0 cursor-col-resize rounded-full bg-line hover:bg-accent/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    />
  );
}
