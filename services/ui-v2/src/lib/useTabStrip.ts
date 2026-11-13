/**
 * Dải tab cuộn ngang dùng chung (#1677): thanh cuộn mảnh theo token (`.scrollbar-ui` trong
 * styles.css, đúng cả light/dark) + tab đang chọn tự cuộn vào vùng nhìn khi nó đổi (bấm, phím,
 * đổi URL). Mọi dải tab `overflow-x-auto` dùng `TAB_STRIP_CLASS` + `useTabStrip()` — không tự
 * viết lại thanh cuộn/cuộn-vào-tầm-nhìn ở từng màn.
 *
 * Gợi ý "còn tab ngoài khung" (#1707): macOS dùng thanh cuộn overlay (ẩn) nên người dùng không thấy tab cuối
 * bị cắt. Hook đặt `data-fade-start` / `data-fade-end` theo vị trí cuộn; `styles.css` làm mờ mép tương ứng
 * (`.tab-strip-fade`). Không còn phần bị cắt ở mép nào thì mép đó không mờ.
 */
import { useEffect, useState } from "react";

/** Lớp cho dải tab: cuộn ngang, thanh cuộn mảnh theo token, chừa chỗ để thanh không đè đáy tab. */
export const TAB_STRIP_CLASS = "scrollbar-ui tab-strip-fade overflow-x-auto pb-1.5";

const ACTIVE = '[aria-selected="true"], [aria-current="page"], [aria-current="step"]';
/** Bề rộng vùng mờ ở mép dải (`.tab-strip-fade` trong styles.css dùng 2.5rem = 40px) — PHẢI khớp CSS. */
export const TAB_STRIP_FADE_PX = 40;
const PAD = 8;
/** Tab đang chọn phải nằm TRỌN ngoài vùng mờ + một đệm nhỏ, không chỉ trong khung (#1732). */
const MARGIN = TAB_STRIP_FADE_PX + PAD;

/**
 * Cuộn NGANG đúng đủ để tab đang chọn lọt vào khung, NGOÀI vùng mờ ở mép (không đụng cuộn dọc
 * của trang). Tab ở sát đầu/cuối dải thì `scrollLeft` tự bị chặn ở 0/max — lúc đó mép ấy không mờ.
 */
export function revealActiveTab(strip: HTMLElement): void {
  const active = strip.querySelector<HTMLElement>(ACTIVE);
  if (!active) return;
  const box = strip.getBoundingClientRect();
  const tab = active.getBoundingClientRect();
  // Khung quá hẹp so với tab: thu đệm lại để hai điều kiện không giằng co (cuộn qua lại mãi).
  const margin = Math.min(MARGIN, Math.max(PAD, (box.width - tab.width) / 2));
  if (tab.left < box.left + margin) strip.scrollLeft -= box.left + margin - tab.left;
  else if (tab.right > box.right - margin) strip.scrollLeft += tab.right - (box.right - margin);
}

/** Còn phần dải bị cắt ở mép trái / phải? (dung sai 1px cho làm tròn). */
export function overflowEdges(strip: HTMLElement): { start: boolean; end: boolean } {
  const max = strip.scrollWidth - strip.clientWidth;
  if (max <= 1) return { start: false, end: false };
  return { start: strip.scrollLeft > 1, end: strip.scrollLeft < max - 1 };
}

function syncFade(strip: HTMLElement): void {
  const { start, end } = overflowEdges(strip);
  strip.dataset.fadeStart = String(start);
  strip.dataset.fadeEnd = String(end);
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
      syncFade(strip); // phần bị cắt đổi theo cuộn / cỡ dải / tab thêm bớt (#1707)
    };
    const onUser = () => { userScrolled = true; };
    const onScroll = () => syncFade(strip);

    sync();
    const mutations = new MutationObserver(sync);
    mutations.observe(strip, {
      subtree: true,
      childList: true,
      characterData: true,
      attributes: true,
      attributeFilter: ["aria-selected", "aria-current"],
    });
    // Mỗi tab đổi cỡ (badge/font) hoặc dải đổi cỡ ⇒ vị trí tab đang chọn + phần bị cắt đổi; jsdom không có ResizeObserver ⇒ bỏ qua.
    const resizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(sync);
    const watchChildren = () => {
      resizes?.disconnect();
      resizes?.observe(strip);
      for (const child of Array.from(strip.children)) resizes?.observe(child);
    };
    watchChildren();
    const rewatch = new MutationObserver(watchChildren);
    rewatch.observe(strip, { childList: true });
    strip.addEventListener("scroll", onScroll, { passive: true });
    strip.addEventListener("wheel", onUser, { passive: true });
    strip.addEventListener("touchmove", onUser, { passive: true });
    strip.addEventListener("pointerdown", onUser);
    void document.fonts?.ready.then(sync);

    return () => {
      mutations.disconnect();
      rewatch.disconnect();
      resizes?.disconnect();
      strip.removeEventListener("scroll", onScroll);
      strip.removeEventListener("wheel", onUser);
      strip.removeEventListener("touchmove", onUser);
      strip.removeEventListener("pointerdown", onUser);
    };
  }, [strip]);
  return setStrip;
}
