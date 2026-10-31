import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { revealActiveTab, TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";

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
    expect(el.className).toContain("scrollbar-tabs");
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
          && !l.includes("scrollbar-sidebar") && !l.includes("scrollbar-tabs"))
        .map((l) => `${f}: ${l.trim().slice(0, 80)}`));
    expect(offenders).toEqual([]);
  });
});
