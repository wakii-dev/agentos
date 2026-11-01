/**
 * Dải tab cuộn ngang dùng chung (#1677): thanh cuộn mảnh theo token (`.scrollbar-ui` trong
 * styles.css, đúng cả light/dark) + tab đang chọn tự cuộn vào vùng nhìn khi nó đổi (bấm, phím,
 * đổi URL). Mọi dải tab `overflow-x-auto` dùng `TAB_STRIP_CLASS` + `useTabStrip()` — không tự
 * viết lại thanh cuộn/cuộn-vào-tầm-nhìn ở từng màn.
 */
import { useEffect, useState } from "react";

/** Lớp cho dải tab: cuộn ngang, thanh cuộn mảnh theo token, chừa chỗ để thanh không đè đáy tab. */
export const TAB_STRIP_CLASS = "scrollbar-ui overflow-x-auto pb-1.5";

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
 *
 * Cuộn lại tab đang chọn khi: (a) nó ĐỔI (bấm, phím, URL); (b) dải ĐỔI KÍCH THƯỚC sau lần cuộn đầu —
 * badge số đếm nạp muộn, tab thêm/bớt theo quyền, font web về làm tab rộng ra (#1677 reopen: mở thẳng
 * `/kb-admin?tab=config` ở 390px, badge về sau đẩy tab ra ngoài khung 169px). Sau khi NGƯỜI DÙNG tự
 * cuộn (wheel/chạm/kéo thanh), thay đổi kích thước KHÔNG giật dải về tab đang chọn — chỉ đổi tab mới cuộn lại.
 */
export function useTabStrip<T extends HTMLElement = HTMLDivElement>(): (node: T | null) => void {
  const [strip, setStrip] = useState<T | null>(null);
  useEffect(() => {
    if (!strip) return;
    let lastActive: Element | null = null;
    let userScrolled = false;

    const sync = () => {
      const active = strip.querySelector(ACTIVE);
      if (active !== lastActive) {
        lastActive = active;
        userScrolled = false; // tab mới được chọn ⇒ luôn đưa nó vào khung
      }
      if (!userScrolled) revealActiveTab(strip);
    };
    const onUser = () => { userScrolled = true; };

    sync();
    const mutations = new MutationObserver(sync);
    mutations.observe(strip, {
      subtree: true,
      childList: true,
      characterData: true,
      attributes: true,
      attributeFilter: ["aria-selected", "aria-current"],
    });
    // Mỗi tab đổi cỡ (badge/font) hoặc dải đổi cỡ ⇒ vị trí tab đang chọn đổi; ResizeObserver không có ở jsdom cũ.
    const resizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(sync);
    const watchChildren = () => {
      resizes?.disconnect();
      resizes?.observe(strip);
      for (const child of Array.from(strip.children)) resizes?.observe(child);
    };
    watchChildren();
    const rewatch = new MutationObserver(watchChildren);
    rewatch.observe(strip, { childList: true });
    strip.addEventListener("wheel", onUser, { passive: true });
    strip.addEventListener("touchmove", onUser, { passive: true });
    strip.addEventListener("pointerdown", onUser);
    void document.fonts?.ready.then(sync);

    return () => {
      mutations.disconnect();
      rewatch.disconnect();
      resizes?.disconnect();
      strip.removeEventListener("wheel", onUser);
      strip.removeEventListener("touchmove", onUser);
      strip.removeEventListener("pointerdown", onUser);
    };
  }, [strip]);
  return setStrip;
}
