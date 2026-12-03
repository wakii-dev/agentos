import { vi } from "vitest";

/**
 * Ghi lại các lần nút tải bấm thẻ `<a download>` ẩn (`useFileDownload` tải ngay trên trang) và
 * theo dõi `window.open` — test khẳng định link đúng và KHÔNG có tab mới nào được mở.
 */
export function spyDownloads() {
  const hrefs: string[] = [];
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    if (this.hasAttribute("download")) hrefs.push(this.href);
  });
  const open = vi.spyOn(window, "open");
  return { hrefs, open, restore: () => { click.mockRestore(); open.mockRestore(); } };
}
