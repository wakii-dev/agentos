/**
 * #1677 reopen — mở THẲNG URL của tab cuối: tab đang chọn đã được cuộn vào khung lúc mount, nhưng dải còn rộng
 * thêm SAU đó (badge đếm nạp muộn, tab thêm theo quyền, font web về) nên tab bị đẩy ra ngoài. Số đo Chromium thật
 * trước khi sửa: /kb-admin?tab=config che 169px ở 390px, /admin/* che 15–29px. jsdom không có layout ⇒ dựng hình học
 * giả: vị trí tab = offset trong nội dung − scrollLeft, khung nhìn rộng 100.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";

const VIEW = 200;
let tabOffset = 0; // vị trí trái của tab đang chọn trong nội dung
let tabWidth = 60;
let resizeCallbacks: Array<() => void> = [];

class FakeResizeObserver {
  constructor(cb: () => void) { resizeCallbacks.push(cb); }
  observe() {}
  disconnect() {}
  unobserve() {}
}

function layout(strip: HTMLElement) {
  strip.getBoundingClientRect = () => ({ left: 0, right: VIEW, width: VIEW, top: 0, bottom: 20, height: 20, x: 0, y: 0, toJSON: () => ({}) });
  const active = strip.querySelector('[aria-selected="true"]') as HTMLElement;
  active.getBoundingClientRect = () => {
    const left = tabOffset - strip.scrollLeft;
    return { left, right: left + tabWidth, width: tabWidth, top: 0, bottom: 20, height: 20, x: left, y: 0, toJSON: () => ({}) };
  };
}

function Strip({ withBadge }: { withBadge?: boolean }) {
  const ref = useTabStrip();
  const [active, setActive] = useState("last");
  return (
    <div ref={ref} role="tablist" data-testid="strip" className={TAB_STRIP_CLASS}>
      <button role="tab" aria-selected={active === "first"} onClick={() => setActive("first")}>first</button>
      <button role="tab" aria-selected={active === "last"} onClick={() => setActive("last")}>
        last{withBadge && <span>640</span>}
      </button>
    </div>
  );
}

beforeEach(() => {
  resizeCallbacks = [];
  vi.stubGlobal("ResizeObserver", FakeResizeObserver);
  tabOffset = 300;
  tabWidth = 60;
});
afterEach(() => vi.unstubAllGlobals());

describe("useTabStrip — dải đổi cỡ sau lần cuộn đầu (#1677 reopen)", () => {
  it("ResizeObserver báo đổi cỡ (badge/font) ⇒ tab đang chọn được cuộn lại vào khung", async () => {
    render(<Strip />);
    const strip = screen.getByTestId("strip");
    layout(strip);
    await act(async () => { resizeCallbacks.forEach((cb) => cb()); });
    expect(strip.scrollLeft).toBe(300 + 60 - VIEW + 48); // lần đầu: tab nằm trọn trong khung

    tabOffset = 340; // badge nạp muộn đẩy tab sang phải 40px
    await act(async () => { resizeCallbacks.forEach((cb) => cb()); });
    expect(strip.scrollLeft).toBe(340 + 60 - VIEW + 48); // đã đuổi theo; trước khi sửa vẫn kẹt ở giá trị cũ
  });

  it("badge chèn vào dải (childList) ⇒ cuộn lại, không cần ResizeObserver", async () => {
    const { rerender } = render(<Strip />);
    const strip = screen.getByTestId("strip");
    layout(strip);
    await act(async () => { resizeCallbacks.forEach((cb) => cb()); });
    const before = strip.scrollLeft;
    tabOffset = 360;
    rerender(<Strip withBadge />);
    await act(async () => { await Promise.resolve(); });
    expect(strip.scrollLeft).toBeGreaterThan(before);
    expect(strip.scrollLeft).toBe(360 + 60 - VIEW + 48);
  });

  it("người dùng đã tự cuộn (wheel) ⇒ đổi cỡ KHÔNG giật dải về tab đang chọn; đổi tab thì cuộn lại", async () => {
    render(<Strip />);
    const strip = screen.getByTestId("strip");
    layout(strip);
    await act(async () => { resizeCallbacks.forEach((cb) => cb()); });
    fireEvent.wheel(strip);
    strip.scrollLeft = 10; // người dùng kéo về đầu dải
    tabOffset = 340;
    await act(async () => { resizeCallbacks.forEach((cb) => cb()); });
    expect(strip.scrollLeft).toBe(10);

    // chọn tab khác (aria-selected đổi) ⇒ luôn đưa vào khung
    fireEvent.click(screen.getByRole("tab", { name: "first" }));
    const first = screen.getByRole("tab", { name: "first" });
    first.getBoundingClientRect = () => {
      const left = 0 - strip.scrollLeft;
      return { left, right: left + 40, width: 40, top: 0, bottom: 20, height: 20, x: left, y: 0, toJSON: () => ({}) };
    };
    await act(async () => { await Promise.resolve(); });
    expect(first.getBoundingClientRect().left).toBeGreaterThanOrEqual(0);
  });
});
