import { describe, expect, it } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { GrowthChart } from "@/components/insights/platform/GrowthChart";
import { RunsChart } from "@/components/insights/platform/RunsChart";
import { TimingCharts } from "@/components/insights/platform/TimingCharts";
import { nearestIndex } from "@/components/insights/platform/Crosshair";
import { platformSummary } from "@/components/insights/platform/__fixtures__/summary";
import { fmtNumber } from "@/lib/format";

/** Vùng bắt chuột: 1 px màn hình = 1 đơn vị viewBox, mép trái ở 100px; khung chứa rộng 600px, mép trái 50px. */
function mockBounds(testId: string, plotWidth: number) {
  const overlay = screen.getByTestId(`${testId}-overlay`);
  overlay.getBoundingClientRect = () => ({ left: 100, top: 20, width: plotWidth, height: 130, right: 100 + plotWidth, bottom: 150, x: 100, y: 20, toJSON: () => ({}) });
  const box = overlay.closest("div") as HTMLElement;
  box.getBoundingClientRect = () => ({ left: 50, top: 10, width: 600, height: 200, right: 650, bottom: 210, x: 50, y: 10, toJSON: () => ({}) });
  return overlay;
}

const summary = platformSummary();
const RUNS_PLOT_W = 480; // 520 - 34 - 6 (RunsChart)
const RUNS_SLOT = RUNS_PLOT_W / 7;

describe("nearestIndex", () => {
  it("chọn mốc gần nhất, kể cả ngoài hai đầu", () => {
    expect(nearestIndex([10, 20, 30], 12)).toBe(0);
    expect(nearestIndex([10, 20, 30], 26)).toBe(2);
    expect(nearestIndex([10, 20, 30], -50)).toBe(0);
    expect(nearestIndex([10, 20, 30], 500)).toBe(2);
  });
});

describe("crosshair — cột chồng lượt chạy", () => {
  it("rê vào KHOẢNG TRỐNG giữa hai cột vẫn chọn cột gần nhất, vẽ đường dọc và liệt kê đủ bốn nhóm", () => {
    render(<RunsChart rows={summary.runs_by_bucket} granularity="day" />);
    const overlay = mockBounds("platform-runs", RUNS_PLOT_W);
    expect(screen.queryByTestId("platform-runs-tip")).toBeNull();
    // x = đúng mép giữa cột 1 và cột 2 nhích sang cột 2 một chút → cột 2 (không phải đúng thân cột).
    fireEvent.pointerMove(overlay, { clientX: 100 + RUNS_SLOT * 2 + 1, clientY: 60 });
    const row = summary.runs_by_bucket[2];
    const tip = screen.getByTestId("platform-runs-tip");
    expect(tip.textContent).toContain("14/12");
    expect(within(tip).getByTestId("platform-runs-tip-full_auto").textContent).toContain(fmtNumber(row.full_auto));
    expect(within(tip).getByTestId("platform-runs-tip-human").textContent).toContain(fmtNumber(row.human));
    expect(within(tip).getByTestId("platform-runs-tip-running").textContent).toContain(fmtNumber(row.running));
    expect(within(tip).getByTestId("platform-runs-tip-failed").textContent).toContain(fmtNumber(row.failed));
    const line = screen.getByTestId("platform-runs-crosshair-line");
    expect(Number(line.getAttribute("x1"))).toBeCloseTo(34 + RUNS_SLOT * 2.5, 5);
    expect(screen.getByTestId("platform-runs-plot").getAttribute("aria-describedby")).toBe(tip.id);
  });

  it("rời vùng vẽ ⇒ ẩn đường dọc và tooltip", () => {
    render(<RunsChart rows={summary.runs_by_bucket} granularity="day" />);
    const overlay = mockBounds("platform-runs", RUNS_PLOT_W);
    fireEvent.pointerMove(overlay, { clientX: 150 });
    expect(screen.getByTestId("platform-runs-tip")).toBeTruthy();
    fireEvent.pointerLeave(overlay);
    expect(screen.queryByTestId("platform-runs-tip")).toBeNull();
    expect(screen.queryByTestId("platform-runs-crosshair-line")).toBeNull();
  });

  it("tooltip lật sang trái khi đường dọc ở nửa phải của khung, sang phải khi ở nửa trái", () => {
    render(<RunsChart rows={summary.runs_by_bucket} granularity="day" />);
    const overlay = mockBounds("platform-runs", RUNS_PLOT_W);
    fireEvent.pointerMove(overlay, { clientX: 100 + 10 });
    expect(screen.getByTestId("platform-runs-tip").getAttribute("data-side")).toBe("right");
    fireEvent.pointerMove(overlay, { clientX: 100 + RUNS_PLOT_W - 5 });
    expect(screen.getByTestId("platform-runs-tip").getAttribute("data-side")).toBe("left");
  });

  it("bàn phím: mũi tên trái/phải đổi mốc, Esc ẩn; aria-label của biểu đồ giữ nguyên", () => {
    render(<RunsChart rows={summary.runs_by_bucket} granularity="day" />);
    mockBounds("platform-runs", RUNS_PLOT_W);
    const plot = screen.getByTestId("platform-runs-plot");
    const label = plot.getAttribute("aria-label");
    expect(label).toMatch(/^Lượt chạy theo ngày: tổng/);
    fireEvent.keyDown(plot, { key: "ArrowLeft" });
    expect(screen.getByTestId("platform-runs-tip").textContent).toContain("18/12");
    fireEvent.keyDown(plot, { key: "ArrowLeft" });
    expect(screen.getByTestId("platform-runs-tip").textContent).toContain("17/12");
    fireEvent.keyDown(plot, { key: "Home" });
    expect(screen.getByTestId("platform-runs-tip").textContent).toContain("12/12");
    fireEvent.keyDown(plot, { key: "ArrowRight" });
    expect(screen.getByTestId("platform-runs-tip").textContent).toContain("13/12");
    fireEvent.keyDown(plot, { key: "Escape" });
    expect(screen.queryByTestId("platform-runs-tip")).toBeNull();
    expect(plot.getAttribute("aria-label")).toBe(label);
  });

  it("vẫn giữ <title> của từng cột (mô tả cho trình đọc màn hình)", () => {
    render(<RunsChart rows={summary.runs_by_bucket} granularity="day" />);
    const bar = screen.getByTestId("platform-runs-bar-2026-12-12");
    expect(bar.querySelector("title")?.textContent).toContain("12/12");
  });
});

describe("crosshair — đà tăng (hai đường)", () => {
  it("tooltip nêu cả hai đường tại tháng gần nhất", () => {
    render(<GrowthChart growth={summary.growth} />);
    const plotW = 360 - 30 - 10;
    const overlay = mockBounds("platform-growth", plotW);
    // Tháng thứ 4 (index 3) nằm ở x = 30 + 3/11 * plotW.
    fireEvent.pointerMove(overlay, { clientX: 100 + (3 / 11) * plotW + 4 });
    const tip = screen.getByTestId("platform-growth-tip");
    const g = summary.growth[3];
    expect(tip.textContent).toContain("04/26");
    expect(within(tip).getByTestId("platform-growth-tip-workers").textContent).toContain(fmtNumber(g.workers));
    expect(within(tip).getByTestId("platform-growth-tip-workflows").textContent).toContain(fmtNumber(g.workflows));
  });
});

describe("TimingCharts — một thẻ thời gian theo mốc", () => {
  it("chỉ còn thẻ thời gian xử lý, không còn thẻ theo quy trình / lưới hai cột", () => {
    render(<TimingCharts summary={summary} />);
    expect(screen.getByTestId("platform-timing")).toBeTruthy();
    expect(screen.queryByTestId("platform-timing-workflows")).toBeNull();
    expect(screen.queryByTestId("platform-timing-row")).toBeNull();
    expect(screen.getByTestId("platform-timing").className).toContain("h-full");
  });

  it("tooltip nêu máy / chờ / p90; mốc không có số ghi '—'", () => {
    render(<TimingCharts summary={summary} />);
    const plotW = 360 - 30 - 6;
    const overlay = mockBounds("platform-timing", plotW);
    const slot = plotW / 7;
    fireEvent.pointerMove(overlay, { clientX: 100 + slot * 0.5 });
    const first = within(screen.getByTestId("platform-timing-tip"));
    expect(first.getByTestId("platform-timing-tip-machine").textContent).toContain("1′40″");
    expect(first.getByTestId("platform-timing-tip-wait").textContent).toContain("2′10″");
    expect(first.getByTestId("platform-timing-tip-p90").textContent).toContain("11′40″");
    fireEvent.pointerMove(overlay, { clientX: 100 + slot * 2.5 });
    const empty = within(screen.getByTestId("platform-timing-tip"));
    expect(empty.getByTestId("platform-timing-tip-machine").textContent).toContain("—");
    expect(empty.getByTestId("platform-timing-tip-p90").textContent).toContain("—");
  });
});
