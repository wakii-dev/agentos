/**
 * Biểu đồ "Nhắc ticket im lặng" ở mọi kỳ (spec insights-ticket-dashboard R-13, §Design 5b). jsdom không có layout nên
 * "rộng bằng khoảng cách hai điểm", "không đè nhau" đọc từ `style.left/width` (% của vùng vẽ) — chính con số trình
 * duyệt dùng để đặt cột; "chấm ẩn" đọc từ lớp CSS (`opacity-0` + `group-hover`) và `data-dots` của nhóm.
 * Bề rộng khung chưa đo được ⇒ `ReminderPlot` dùng 640px giả định, nên mốc trục ngang xác định.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ReminderChart } from "@/components/insights/ReminderChart";
import {
  axisLabelIndexes, columnSpan, dotMode, dotTop, labelSide, labelledPoints, niceTicks, place,
} from "@/components/insights/reminderGeometry";
import type { ReminderPoint, RemindersBlock } from "@/lib/insightsTicketsApi";

const dayAt = (i: number): string => new Date(Date.UTC(2026, 8, 19 + i)).toISOString().slice(0, 10);
const hourAt = (i: number): string => `2026-12-17T${String(i).padStart(2, "0")}:00`;

function makeBlock(n: number, opts: { hour?: boolean; nulls?: number[]; tickets?: (i: number) => number } = {}): RemindersBlock {
  const { hour = false, nulls = [], tickets = (i) => 5 + (i % 7) } = opts;
  const points: ReminderPoint[] = Array.from({ length: n }, (_, i) => ({
    at: hour ? hourAt(i) : dayAt(90 - n + i),
    tickets: nulls.includes(i) ? null : tickets(i),
    failed: 0,
  }));
  return { granularity: hour ? "hour" : "day", last_run_at: "2026-12-17T01:00:00Z", points };
}

const ats = (b: RemindersBlock): string[] => b.points.map((p) => p.at);

function renderChart(block: RemindersBlock, onOpen = vi.fn()) {
  const view = render(<ReminderChart block={block} today="2026-12-17" onOpen={onOpen} />);
  return { ...view, onOpen };
}

const columns = (root: HTMLElement): HTMLElement[] => Array.from(root.querySelectorAll<HTMLElement>('[data-testid^="reminder-point-"]'));
const xLabels = (root: HTMLElement): string[] =>
  Array.from(root.querySelectorAll('[data-testid^="reminder-xlabel-"]')).map((el) => el.getAttribute("data-testid")?.slice("reminder-xlabel-".length) ?? "");

afterEach(() => {
  Reflect.deleteProperty(HTMLElement.prototype, "scrollWidth");
});

describe("kỳ 90 ngày: rê và bấm trúng từng ngày, không chấm đè nhau", () => {
  const NULLS = [10, 11, 50];
  const block = makeBlock(90, { nulls: NULLS });
  const all = ats(block);
  const knownIdx = all.map((_, i) => i).filter((i) => !NULLS.includes(i));

  it("90 điểm trừ các ngày không quét = số nút; ngày không quét để trống, không có nút", () => {
    const { container } = renderChart(block);
    expect(columns(container)).toHaveLength(90 - NULLS.length);
    for (const i of NULLS) expect(screen.queryByTestId(`reminder-point-${all[i]}`)).toBeNull();
    for (const i of knownIdx) expect(screen.getByTestId(`reminder-point-${all[i]}`).tagName).toBe("BUTTON");
  });

  it("cột rộng bằng khoảng cách hai điểm (đầu/cuối cắt ở mép), kề nhau liền mép, không bao giờ đè nhau", () => {
    const { container } = renderChart(block);
    const cols = columns(container).map((el) => ({ left: parseFloat(el.style.left), width: parseFloat(el.style.width) }));
    const step = 100 / 89;
    cols.forEach((c, k) => {
      const edge = knownIdx[k] === 0 || knownIdx[k] === 89;
      expect(c.width, `cột ${knownIdx[k]}`).toBeCloseTo(edge ? step / 2 : step, 2);
    });
    expect(cols[0].left).toBeCloseTo(0, 3);
    expect(cols[cols.length - 1].left + cols[cols.length - 1].width).toBeCloseTo(100, 2);
    for (let k = 1; k < cols.length; k++) {
      const gap = cols[k].left - (cols[k - 1].left + cols[k - 1].width);
      expect(gap, `giữa ${knownIdx[k - 1]} và ${knownIdx[k]}`).toBeGreaterThan(-0.001);
      // Hai ngày liền nhau thì cột liền mép; có ngày trống ở giữa thì hở đúng số ngày trống.
      expect(gap).toBeCloseTo((knownIdx[k] - knownIdx[k - 1] - 1) * step, 2);
    }
  });

  it("cột bắt đầu ở mép trên vùng vẽ (top-6, tooltip nằm gọn trong lề 24px) và KHÔNG bị ép tối thiểu 24px của HoverTip", () => {
    const { container } = renderChart(block);
    for (const col of columns(container)) {
      expect(col.className).toContain("top-6");
      expect(col.className).toContain("bottom-0");
      expect(col.className).not.toContain("inset-y-0");
      expect(col.className).toContain("min-w-0");
      expect(col.className).not.toContain("min-w-6");
      expect(col.className).not.toContain("min-h-6");
    }
  });

  it("tooltip không xuống dòng sát mép phải: w-max, vẫn giới hạn max-w-xs", () => {
    renderChart(block);
    fireEvent.mouseEnter(screen.getByTestId(`reminder-point-${all[89]}`));
    const tip = screen.getByRole("tooltip");
    expect(tip.className).toContain("w-max");
    expect(tip.className).toContain("max-w-xs");
  });

  it("quá 31 mốc ⇒ chấm ẩn, chỉ hiện khi rê / focus cột; riêng mốc có nhãn số (đầu, cao nhất, cuối) chấm hiện cố định", () => {
    const { container } = renderChart(block);
    expect(screen.getByTestId("reminder-plot").getAttribute("data-dots")).toBe("hover");
    const dots = Array.from(container.querySelectorAll<HTMLElement>('[data-testid^="reminder-dot-"]'));
    expect(dots).toHaveLength(90 - NULLS.length);
    const labelled = new Set(
      Array.from(container.querySelectorAll('[data-testid^="reminder-label-"]')).map((el) => el.getAttribute("data-testid")?.slice("reminder-label-".length) ?? ""),
    );
    expect([...labelled].sort()).toEqual([all[0], all[6], all[89]].sort());
    for (const dot of dots) {
      const at = dot.getAttribute("data-testid")?.slice("reminder-dot-".length) ?? "";
      if (labelled.has(at)) {
        expect(dot.className, at).not.toContain("opacity-0");
        continue;
      }
      expect(dot.className).toContain("opacity-0");
      expect(dot.className).toContain("group-hover:opacity-100");
      expect(dot.className).toContain("group-focus-visible:opacity-100");
    }
    for (const col of columns(container)) expect(col.className).toContain("group");
  });

  it("mỗi điểm rộng tối thiểu 8px: khung trong 720px, cuộn ngang trong khối", () => {
    renderChart(block);
    expect(screen.getByTestId("reminder-inner").style.minWidth).toBe("720px");
    expect(screen.getByTestId("reminder-scroller").className).toContain("overflow-x-auto");
  });

  it("trục ngang theo tuần đếm LÙI từ mốc cuối (… 03/12, 10/12, 17/12), mốc cuối luôn có chữ", () => {
    const { container } = renderChart(block);
    const labels = xLabels(container);
    expect(labels).toEqual(Array.from({ length: 13 }, (_, k) => all[5 + 7 * k]));
    expect(labels.slice(-3).map((at) => screen.getByTestId(`reminder-xlabel-${at}`).textContent)).toEqual(["03/12", "10/12", "17/12"]);
    expect(screen.queryByTestId(`reminder-xlabel-${all[84]}`)).toBeNull();
  });

  it("bấm một cột mở đúng danh sách của ngày đó; rê hiện tooltip của ngày đó", () => {
    const { onOpen } = renderChart(block);
    const col = screen.getByTestId(`reminder-point-${all[40]}`);
    fireEvent.mouseEnter(col);
    expect(screen.getByRole("tooltip").textContent).toContain("ticket đã nhắc");
    fireEvent.click(col);
    expect(onOpen).toHaveBeenCalledWith({ metric: "reminder", value: all[40], period: "current" });
  });

  it("nhãn số: điểm cao nhất sát điểm cuối không đè nhãn cuối; đầu và cuối luôn có", () => {
    renderChart(makeBlock(90, { tickets: (i) => (i === 88 ? 99 : 5) }));
    const b = makeBlock(90);
    expect(screen.getByTestId(`reminder-label-${ats(b)[89]}`)).toBeTruthy();
    expect(screen.getByTestId(`reminder-label-${ats(b)[0]}`)).toBeTruthy();
    expect(screen.queryByTestId(`reminder-label-${ats(b)[88]}`)).toBeNull();
  });

  it("nhãn số: điểm cao nhất ở giữa vẫn có nhãn, nhãn đầu dóng trái và nhãn cuối dóng phải", () => {
    renderChart(makeBlock(90, { tickets: (i) => (i === 40 ? 99 : 5) }));
    const b = makeBlock(90);
    expect(screen.getByTestId(`reminder-label-${ats(b)[40]}`).textContent).toBe("99");
    expect(screen.getByTestId(`reminder-label-${ats(b)[0]}`).className).not.toContain("-translate-x");
    expect(screen.getByTestId(`reminder-label-${ats(b)[89]}`).className).toContain("-translate-x-full");
  });
});

describe("các kỳ khác dùng cùng một biểu đồ", () => {
  it("7 ngày: ghi hết mọi ngày, chấm luôn hiện", () => {
    const b = makeBlock(7);
    const { container } = renderChart(b);
    expect(xLabels(container)).toEqual(ats(b));
    expect(screen.getByTestId("reminder-plot").getAttribute("data-dots")).toBe("always");
    for (const dot of container.querySelectorAll<HTMLElement>('[data-testid^="reminder-dot-"]')) {
      expect(dot.className).not.toContain("opacity-0");
      expect(dot.className).not.toMatch(/(^|\s)hidden(\s|$)/);
    }
  });

  it("30 ngày: mốc thưa đếm lùi từ mốc cuối; chấm ẩn ở màn hẹp (dưới sm) nhưng hiện khi rê, trừ mốc có nhãn số", () => {
    const b = makeBlock(30);
    const { container } = renderChart(b);
    const a = ats(b);
    expect(xLabels(container)).toEqual(Array.from({ length: 10 }, (_, k) => a[2 + 3 * k]));
    expect(screen.getByTestId("reminder-plot").getAttribute("data-dots")).toBe("wide");
    const dot = screen.getByTestId(`reminder-dot-${a[3]}`);
    expect(dot.className).toContain("hidden");
    expect(dot.className).toContain("sm:block");
    expect(dot.className).toContain("group-hover:block");
    // Mốc đầu, cao nhất (5 + 6 = 11 ở ngày thứ 7) và cuối có nhãn số ⇒ chấm luôn hiện, cả ở màn hẹp.
    for (const i of [0, 6, 29]) {
      expect(screen.getByTestId(`reminder-label-${a[i]}`)).toBeTruthy();
      expect(screen.getByTestId(`reminder-dot-${a[i]}`).className, a[i]).not.toMatch(/(^|\s)hidden(\s|$)/);
    }
  });

  it("Hôm nay (24 giờ): mỗi 3 giờ một mốc, mốc cuối luôn có", () => {
    const b = makeBlock(24, { hour: true });
    const { container } = renderChart(b);
    const a = ats(b);
    expect(xLabels(container)).toEqual([0, 3, 6, 9, 12, 15, 18, 21].map((i) => a[i]).concat(a[23]));
    expect(screen.getByTestId(`reminder-xlabel-${a[3]}`).textContent).toBe("03:00");
    expect(screen.getByTestId("reminder-plot").getAttribute("data-dots")).toBe("wide");
  });

  it("chỉ có một điểm có số (vd Hôm nay mới quét một lần): chấm vẫn hiện vì không có đường nối", () => {
    const b = makeBlock(24, { hour: true, nulls: Array.from({ length: 24 }, (_, i) => i).filter((i) => i !== 8) });
    renderChart(b);
    expect(screen.getByTestId("reminder-plot").getAttribute("data-dots")).toBe("always");
    const dot = screen.getByTestId(`reminder-dot-${hourAt(8)}`);
    expect(dot.className).not.toContain("opacity-0");
    expect(dot.className).not.toMatch(/(^|\s)hidden(\s|$)/);
    expect(screen.getAllByTestId(/^reminder-point-/)).toHaveLength(1);
  });

  it("trục tung có đường kẻ nhạt và nhãn ở các mốc tròn", () => {
    const b = makeBlock(7, { tickets: (i) => [9, 8, 20, 40, 52, 30, 45][i] });
    const { container } = renderChart(b);
    const ticks = Array.from(container.querySelectorAll('[data-testid^="reminder-ytick-"]')).map((el) => el.textContent);
    expect(ticks).toEqual(["0", "20", "40", "60"]);
  });

  it("biểu đồ cao 15rem", () => {
    renderChart(makeBlock(7));
    expect(screen.getByTestId("reminder-inner").className).toContain("h-60");
  });
});

describe("nhãn số tránh đường kẻ", () => {
  const lab = (b: RemindersBlock, i: number) => screen.getByTestId(`reminder-label-${ats(b)[i]}`);

  it("điểm có điểm liền kề cao hơn ⇒ nhãn nằm DƯỚI điểm; đỉnh và điểm không bị đường đi lên che ⇒ nhãn ở trên", () => {
    const b = makeBlock(7, { tickets: (i) => [20, 50, 10, 10, 10, 10, 10][i] });
    renderChart(b);
    expect(lab(b, 0).getAttribute("data-side")).toBe("below");
    expect(lab(b, 0).className).toContain("pt-2");
    expect(lab(b, 0).className).not.toContain("-translate-y-full");
    expect(lab(b, 1).getAttribute("data-side")).toBe("above");
    expect(lab(b, 1).className).toContain("-translate-y-full");
    expect(lab(b, 6).getAttribute("data-side")).toBe("above");
  });

  it("điểm sát đáy (≤12% cách đáy) giữ nhãn ở trên dù liền kề cao hơn", () => {
    const b = makeBlock(7, { tickets: (i) => [5, 50, 10, 10, 10, 10, 10][i] });
    renderChart(b);
    expect(lab(b, 0).getAttribute("data-side")).toBe("above");
  });
});

describe("mở ra ở điểm mới nhất", () => {
  it("cuộn tới cuối khi vào và mỗi khi đổi kỳ", () => {
    Object.defineProperty(HTMLElement.prototype, "scrollWidth", { configurable: true, get: () => 900 });
    const { rerender } = renderChart(makeBlock(90));
    expect(screen.getByTestId("reminder-scroller").scrollLeft).toBe(900);

    screen.getByTestId("reminder-scroller").scrollLeft = 0;
    Object.defineProperty(HTMLElement.prototype, "scrollWidth", { configurable: true, get: () => 1200 });
    rerender(<ReminderChart block={makeBlock(30)} today="2026-12-17" onOpen={vi.fn()} />);
    expect(screen.getByTestId("reminder-scroller").scrollLeft).toBe(1200);
  });
});

describe("hình học thuần", () => {
  it("niceTicks: mốc tròn nguyên, tối đa 4 khoảng, mốc cuối ≥ giá trị lớn nhất", () => {
    expect(niceTicks(52)).toEqual([0, 20, 40, 60]);
    expect(niceTicks(7)).toEqual([0, 2, 4, 6, 8]);
    expect(niceTicks(0)).toEqual([0, 1]);
    expect(niceTicks(480)).toEqual([0, 200, 400, 600]);
  });

  it("columnSpan: mọi cặp cột kề nhau liền mép với n bất kỳ", () => {
    for (const n of [2, 7, 24, 31, 90, 200]) {
      for (let i = 1; i < n; i++) {
        const a = columnSpan(i - 1, n);
        const b = columnSpan(i, n);
        expect(b.left, `n=${n} i=${i}`).toBeCloseTo(a.left + a.width, 6);
      }
      expect(columnSpan(0, n).left).toBe(0);
      const last = columnSpan(n - 1, n);
      expect(last.left + last.width).toBeCloseTo(100, 6);
    }
    expect(columnSpan(0, 1)).toEqual({ left: 0, width: 100 });
  });

  it("dotMode: ≤14 luôn hiện, 15–31 ẩn ở màn hẹp, >31 chỉ khi rê; một điểm có số luôn hiện", () => {
    expect(dotMode(7, 7)).toBe("always");
    expect(dotMode(14, 14)).toBe("always");
    expect(dotMode(15, 15)).toBe("wide");
    expect(dotMode(31, 31)).toBe("wide");
    expect(dotMode(32, 32)).toBe("hover");
    expect(dotMode(90, 1)).toBe("always");
  });

  it("axisLabelIndexes: ngày đếm lùi từ mốc cuối; hai nhãn kề nhau cách ≥ ~56px ở mọi bề rộng, mốc cuối luôn có", () => {
    const narrowest = (720 - 16) / 89;
    expect(axisLabelIndexes(90, "day", narrowest).slice(-3)).toEqual([75, 82, 89]);
    expect(axisLabelIndexes(30, "day", 21.5)).toEqual(Array.from({ length: 10 }, (_, k) => 2 + 3 * k));
    for (const n of [7, 14, 30, 90]) {
      for (const step of [narrowest, 12, 21.5, 60, 104]) {
        const idx = axisLabelIndexes(n, "day", step);
        expect(idx[idx.length - 1], `n=${n} step=${step}`).toBe(n - 1);
        for (let k = 1; k < idx.length; k++) expect((idx[k] - idx[k - 1]) * step, `n=${n} step=${step}`).toBeGreaterThanOrEqual(55);
      }
    }
    // Trục giờ vẫn neo từ 0 giờ để rơi vào giờ tròn.
    expect(axisLabelIndexes(24, "hour", (640 - 16) / 23)).toEqual([0, 3, 6, 9, 12, 15, 18, 21, 23]);
  });

  it("labelSide: liền kề cao hơn ⇒ dưới; điểm null, điểm sát đáy, đỉnh, điểm đơn ⇒ trên", () => {
    const p = (at: string, tickets: number | null): ReminderPoint => ({ at, tickets, failed: 0 });
    const pts = [p("a", 20), p("b", 50), p("c", null), p("d", 10), p("e", 40)];
    const placed = place(pts, 60);
    expect(labelSide(placed, 0)).toBe("below");
    expect(labelSide(placed, 1)).toBe("above");
    expect(labelSide(placed, 2)).toBe("above");
    expect(labelSide(placed, 3)).toBe("below");
    expect(labelSide(placed, 4)).toBe("above");
    // Điểm liền kề bị null thì không tính (đường bị ngắt, không đi qua nhãn).
    expect(labelSide(place([p("a", 30), p("b", null), p("c", 50)], 60), 0)).toBe("above");
    // 5/60 ⇒ y ≈ 91,7%: cách đáy 8,3% ≤ 12% ⇒ không đủ chỗ dưới điểm.
    expect(labelSide(place([p("a", 5), p("b", 50)], 60), 0)).toBe("above");
    expect(labelSide(place([p("a", 5)], 60), 0)).toBe("above");
  });

  it("dotTop: chấm tính theo vùng vẽ = cột trừ 1,5rem lề đáy (cột bắt đầu ở mép trên vùng vẽ)", () => {
    expect(dotTop(0)).toBe("calc((100% - 1.5rem) * 0.0000)");
    expect(dotTop(25)).toBe("calc((100% - 1.5rem) * 0.2500)");
    expect(dotTop(100)).toBe("calc((100% - 1.5rem) * 1.0000)");
  });

  it("axisLabelIndexes: khung hẹp thì thưa hơn, vẫn luôn có mốc cuối", () => {
    const wide = axisLabelIndexes(7, "day", 100);
    expect(wide).toEqual([0, 1, 2, 3, 4, 5, 6]);
    const narrow = axisLabelIndexes(7, "day", 20);
    expect(narrow[narrow.length - 1]).toBe(6);
    expect(narrow.length).toBeLessThan(7);
    expect(axisLabelIndexes(1, "day", 600)).toEqual([0]);
    expect(axisLabelIndexes(0, "day", 600)).toEqual([]);
  });

  it("labelledPoints: ưu tiên cuối, cao nhất, đầu; hai nhãn gần nhau thì bỏ nhãn ưu tiên thấp", () => {
    const p = (at: string, tickets: number | null): ReminderPoint => ({ at, tickets, failed: 0 });
    const pts = [p("a", 1), p("b", 9), p("c", 3), p("d", 2)];
    expect([...labelledPoints(pts)].sort()).toEqual(["a", "b", "d"]);
    // gần nhau nhưng một nhãn trên, một nhãn dưới điểm ⇒ giữ cả hai (đỉnh sát mốc cuối, vd 52 rồi 45)
    expect([...labelledPoints(pts, 12)].sort()).toEqual(["b", "d"]);
    expect([...labelledPoints([p("a", 9), p("b", null), p("c", 8)], 12)]).toEqual(["c"]);
    expect([...labelledPoints([p("a", null), p("b", null)])]).toEqual([]);
  });
});
