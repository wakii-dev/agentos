/**
 * Dải tab cuộn ngang dùng chung (#1677): thanh cuộn mảnh theo token (`.scrollbar-tabs` trong
 * styles.css, đúng cả light/dark) + tab đang chọn tự cuộn vào vùng nhìn khi nó đổi (bấm, phím,
 * đổi URL). Mọi dải tab `overflow-x-auto` dùng `TAB_STRIP_CLASS` + `useTabStrip()` — không tự
 * viết lại thanh cuộn/cuộn-vào-tầm-nhìn ở từng màn.
 */
import { useEffect, useState } from "react";

/** Lớp cho dải tab: cuộn ngang, thanh cuộn mảnh theo token, chừa chỗ để thanh không đè đáy tab. */
export const TAB_STRIP_CLASS = "scrollbar-tabs overflow-x-auto pb-1.5";

const ACTIVE = '[aria-selected="true"], [aria-current="page"], [aria-current="step"]';
const PAD = 8;

/** Cuộn NGANG đúng đủ để tab đang chọn lọt vào khung (không đụng cuộn dọc của trang). */
export function revealActiveTab(strip: HTMLElement): void {
  const active = strip.querySelector<HTMLElement>(ACTIVE);
  if (!active) return;
  const box = strip.getBoundingClientRect();
  const tab = active.getBoundingClientRect();
  if (tab.left < box.left) strip.scrollLeft -= box.left - tab.left + PAD;
  else if (tab.right > box.right) strip.scrollLeft += tab.right - box.right + PAD;
}

/**
 * Trả về ref dạng callback (gắn vào dải tab) — dải có thể xuất hiện muộn (sau khi tải xong) nên
 * effect phụ thuộc vào phần tử, không phải lúc mount.
 */
export function useTabStrip<T extends HTMLElement = HTMLDivElement>(): (node: T | null) => void {
  const [strip, setStrip] = useState<T | null>(null);
  useEffect(() => {
    if (!strip) return;
    revealActiveTab(strip);
    const observer = new MutationObserver(() => revealActiveTab(strip));
    observer.observe(strip, {
      subtree: true,
      attributes: true,
      attributeFilter: ["aria-selected", "aria-current"],
    });
    return () => observer.disconnect();
  }, [strip]);
  return setStrip;
}
