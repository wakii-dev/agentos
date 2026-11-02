import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { overflowEdges, revealActiveTab, TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";

/** jsdom không có layout ⇒ gán hộp chữ nhật giả cho từng phần tử. */
function rect(el: Element, left: number, width: number) {
  el.getBoundingClientRect = () => ({ left, right: left + width, width, top: 0, bottom: 20, height: 20, x: left, y: 0, toJSON: () => ({}) });
}

describe("revealActiveTab — tab đang chọn tự cuộn vào khung (#1677)", () => {
  function strip() {
    const el = document.createElement("div");
    el.innerHTML = '<button role="tab" aria-selected="false">A</button><button role="tab" aria-selected="true">B</button>';
    rect(el, 100, 300); // khung nhìn: 100..400
    return el;
  }

  it("tab nằm lệch phải ngoài khung ⇒ cuộn sang phải đủ để thấy", () => {
    const el = strip();
    rect(el.querySelectorAll("button")[1]!, 380, 80); // right 460 > 400
    el.scrollLeft = 0;
    revealActiveTab(el);
    expect(el.scrollLeft).toBe(460 - 400 + 8);
  });

  it("tab lệch trái ⇒ cuộn ngược; tab đã trong khung ⇒ không đổi", () => {
    const el = strip();
    rect(el.querySelectorAll("button")[1]!, 60, 80); // left 60 < 100
    el.scrollLeft = 200;
    revealActiveTab(el);
    expect(el.scrollLeft).toBe(200 - (100 - 60 + 8));
    rect(el.querySelectorAll("button")[1]!, 150, 80);
    el.scrollLeft = 50;
    revealActiveTab(el);
    expect(el.scrollLeft).toBe(50);
  });
});

function Strip() {
  const ref = useTabStrip();
  const [active, setActive] = useState("a");
  return (
    <div ref={ref} role="tablist" data-testid="strip" className={TAB_STRIP_CLASS}>
      {["a", "b"].map((id) => (
        <button key={id} role="tab" aria-selected={active === id} onClick={() => setActive(id)}>{id}</button>
      ))}
    </div>
  );
}

describe("useTabStrip", () => {
  it("đổi tab được chọn ⇒ dải tự cuộn tới tab đó (MutationObserver), lớp dùng chung có mặt", async () => {
    render(<Strip />);
    const el = screen.getByTestId("strip");
    expect(el.className).toContain("scrollbar-ui");
    expect(el.className).toContain("overflow-x-auto");
    rect(el, 0, 100);
    const [, tabB] = screen.getAllByRole("tab");
    rect(tabB!, 90, 60); // right 150 > 100
    el.scrollLeft = 0;
    await act(async () => { fireEvent.click(tabB!); });
    await act(async () => { await Promise.resolve(); });
    expect(el.scrollLeft).toBe(150 - 100 + 8);
  });
});

describe("mọi dải tab cuộn ngang dùng lớp chung, không tự viết overflow-x-auto (#1677)", () => {
  function walk(dir: string): string[] {
    return readdirSync(dir).flatMap((n) => {
      const p = join(dir, n);
      return statSync(p).isDirectory() ? walk(p) : /\.tsx$/.test(n) && !/\.test\.tsx$/.test(n) ? [p] : [];
    });
  }
  it('không dải tablist/nav nào dùng overflow-x-auto thô (trừ sidebar có thanh cuộn riêng)', () => {
    const offenders = walk(join(process.cwd(), "src")).flatMap((f) =>
      readFileSync(f, "utf8").split("\n")
        .filter((l) => (l.includes('role="tablist"') || l.includes("<nav")) && l.includes("overflow-x-auto")
          && !l.includes("scrollbar-sidebar") && !l.includes("scrollbar-ui"))
        .map((l) => `${f}: ${l.trim().slice(0, 80)}`));
    expect(offenders).toEqual([]);
  });
});

describe("gợi ý còn tab ngoài khung (#1707)", () => {
  /** jsdom không có layout ⇒ giả kích thước cuộn. */
  function sized(scrollWidth: number, clientWidth: number, scrollLeft: number) {
    const el = document.createElement("div");
    Object.defineProperty(el, "scrollWidth", { value: scrollWidth, configurable: true });
    Object.defineProperty(el, "clientWidth", { value: clientWidth, configurable: true });
    el.scrollLeft = scrollLeft;
    return el;
  }

  it("overflowEdges: vừa khung ⇒ không mép nào; tràn ở đầu ⇒ chỉ mép phải; giữa ⇒ cả hai; cuối ⇒ chỉ mép trái", () => {
    expect(overflowEdges(sized(300, 300, 0))).toEqual({ start: false, end: false });
    expect(overflowEdges(sized(1409, 1089, 0))).toEqual({ start: false, end: true });
    expect(overflowEdges(sized(1409, 1089, 100))).toEqual({ start: true, end: true });
    expect(overflowEdges(sized(1409, 1089, 320))).toEqual({ start: true, end: false });
  });

  it("dải tràn ⇒ data-fade-end=true khi mount, đổi khi cuộn; lớp mờ nằm trong TAB_STRIP_CLASS", () => {
    expect(TAB_STRIP_CLASS).toContain("tab-strip-fade");
    function Overflowing() {
      const ref = useTabStrip();
      return (
        <div ref={(node) => {
          if (node) {
            Object.defineProperty(node, "scrollWidth", { value: 1409, configurable: true });
            Object.defineProperty(node, "clientWidth", { value: 1089, configurable: true });
          }
          ref(node);
        }} role="tablist" data-testid="over" className={TAB_STRIP_CLASS}>
          <button role="tab" aria-selected="true">A</button>
        </div>
      );
    }
    render(<Overflowing />);
    const el = screen.getByTestId("over");
    expect(el.dataset.fadeEnd).toBe("true");
    expect(el.dataset.fadeStart).toBe("false");
    el.scrollLeft = 320;
    fireEvent.scroll(el);
    expect(el.dataset.fadeStart).toBe("true");
    expect(el.dataset.fadeEnd).toBe("false");
  });

  it("styles.css có luật mờ mép cho .tab-strip-fade (đỏ nếu xoá)", () => {
    const css = readFileSync(join(process.cwd(), "src/styles.css"), "utf8");
    expect(css).toMatch(/\.tab-strip-fade\[data-fade-end="true"\]\s*\{[^}]*mask-image/);
    expect(css).toMatch(/\.tab-strip-fade\[data-fade-start="true"\]\s*\{[^}]*mask-image/);
  });
});
