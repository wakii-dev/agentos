import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MonitorTable } from "@/components/insights/MonitorTable";
import type { MonitorRow } from "@/lib/insightsTicketsApi";

// Bảng đã tổng: mỗi dòng cộng đủ bảy nhóm bằng `total`.
const ROWS: MonitorRow[] = [
  { monitor: "anhhh30", total: 400, groups: { auto_done: 150, rerun_done: 10, manual_done: 2, system_error: 90, needs_review: 5, running: 130, unconcluded: 13 } },
  { monitor: "hoa.nt", total: 200, groups: { auto_done: 50, rerun_done: 2, manual_done: 0, system_error: 11, needs_review: 2, running: 130, unconcluded: 5 } },
  { monitor: null, total: 54, groups: { auto_done: 8, rerun_done: 0, manual_done: 0, system_error: 0, needs_review: 0, running: 40, unconcluded: 6 } },
];

describe("MonitorTable (R-20)", () => {
  it("vẽ MỘT thanh tổng chia theo Monitor (rộng theo tổng), dòng 'chưa gắn' xám ở cuối; bấm đoạn mở danh sách của Monitor", () => {
    const onOpen = vi.fn();
    render(<MonitorTable monitors={[ROWS[2], ROWS[0], ROWS[1]]} onOpen={onOpen} />);
    const bar = screen.getByTestId("monitor-bar");
    expect(bar.getAttribute("aria-label")).toBe("Tỉ lệ ticket theo Monitor");
    expect(Array.from(bar.querySelectorAll("button")).map((b) => b.getAttribute("data-testid"))).toEqual([
      "monitor-seg-anhhh30", "monitor-seg-hoa.nt", "monitor-seg-__none__",
    ]);
    expect(screen.getByTestId("monitor-seg-anhhh30").style.flexGrow).toBe("400");
    expect(screen.getByTestId("monitor-seg-anhhh30").textContent).toBe("400");
    expect(screen.getByTestId("monitor-seg-__none__").className).toContain("bg-muted");
    expect(screen.getByTestId("monitor-seg-anhhh30").className).not.toContain("bg-muted");
    expect(screen.getByTestId("monitor-seg-hoa.nt").getAttribute("aria-label")).toBe("hoa.nt · 200 ticket. Mở danh sách nguồn.");
    fireEvent.click(screen.getByTestId("monitor-seg-hoa.nt"));
    fireEvent.click(screen.getByTestId("monitor-seg-__none__"));
    expect(onOpen.mock.calls.map((c) => c[0])).toEqual([
      { metric: "monitor", value: "hoa.nt", period: "current" },
      { metric: "monitor", value: "__none__", period: "current" },
    ]);
  });

  it("Monitor không có ticket không có đoạn; kỳ không có ticket ⇒ không vẽ thanh", () => {
    const { rerender } = render(<MonitorTable monitors={[{ monitor: "a", total: 0, groups: {} }, { monitor: "b", total: 3, groups: {} }]} onOpen={vi.fn()} />);
    expect(screen.queryByTestId("monitor-seg-a")).toBeNull();
    expect(screen.getByTestId("monitor-seg-b")).toBeTruthy();
    rerender(<MonitorTable monitors={[]} onOpen={vi.fn()} />);
    expect(screen.queryByTestId("monitor-bar")).toBeNull();
  });

  it("mỗi Monitor một dòng, dòng cuối là 'Chưa gắn Monitor'; có cột Tổng và đủ bảy nhóm Kết quả", () => {
    render(<MonitorTable monitors={ROWS} onOpen={vi.fn()} />);
    const headers = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(headers).toEqual([
      "Monitor", "Tổng", "Trọn luồng", "Chạy lại thành công", "Xử lý tay", "Lỗi hệ thống", "AI chưa chắc", "Đang chạy / chờ người", "Chưa có kết luận",
    ]);
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("rowheader")[0].textContent)).toEqual(["anhhh30", "hoa.nt", "Chưa gắn Monitor"]);
    expect(screen.getByTestId("monitor-total-anhhh30").textContent).toBe("400");
    expect(screen.getByTestId("monitor-cell-hoa.nt-auto_done").textContent).toBe("50");
    expect(screen.getByTestId("monitor-total-__none__").textContent).toBe("54");
  });

  it("dòng 'chưa gắn' luôn ở cuối dù dữ liệu đến thứ tự khác", () => {
    render(<MonitorTable monitors={[ROWS[2], ROWS[0]]} onOpen={vi.fn()} />);
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("rowheader")[0].textContent)).toEqual(["anhhh30", "Chưa gắn Monitor"]);
  });

  it("bấm tổng ⇒ mở metric monitor với value là tên; bấm ô nhóm ⇒ value 'tên|nhóm'; dòng chưa gắn dùng __none__", () => {
    const onOpen = vi.fn();
    render(<MonitorTable monitors={ROWS} onOpen={onOpen} />);
    fireEvent.click(screen.getByTestId("monitor-total-anhhh30"));
    fireEvent.click(screen.getByTestId("monitor-cell-hoa.nt-system_error"));
    fireEvent.click(screen.getByTestId("monitor-total-__none__"));
    fireEvent.click(screen.getByTestId("monitor-cell-__none__-running"));
    expect(onOpen.mock.calls.map((c) => c[0])).toEqual([
      { metric: "monitor", value: "anhhh30", period: "current" },
      { metric: "monitor", value: "hoa.nt|system_error", period: "current" },
      { metric: "monitor", value: "__none__", period: "current" },
      { metric: "monitor", value: "__none__|running", period: "current" },
    ]);
  });

  it("ô bằng 0 vẫn là nút bấm được (số 0 là số thật, không ẩn)", () => {
    const onOpen = vi.fn();
    render(<MonitorTable monitors={ROWS} onOpen={onOpen} />);
    const zero = screen.getByTestId("monitor-cell-hoa.nt-manual_done");
    expect(zero.tagName).toBe("BUTTON");
    expect(zero.textContent).toBe("0");
    fireEvent.click(zero);
    expect(onOpen).toHaveBeenCalledWith({ metric: "monitor", value: "hoa.nt|manual_done", period: "current" });
  });

  it("rê chuột / focus hiện tooltip có số và tỉ lệ trên tổng của Monitor; aria-label đủ nghĩa", () => {
    render(<MonitorTable monitors={ROWS} onOpen={vi.fn()} />);
    const cell = screen.getByTestId("monitor-cell-hoa.nt-auto_done");
    fireEvent.mouseEnter(cell);
    expect(screen.getByRole("tooltip").textContent).toBe("hoa.nt · Trọn luồng · 50 ticket · 25,0%");
    fireEvent.mouseLeave(cell);
    fireEvent.focus(screen.getByTestId("monitor-total-anhhh30"));
    expect(screen.getByRole("tooltip").textContent).toBe("anhhh30 · 400 ticket");
    expect(screen.getByTestId("monitor-total-anhhh30").getAttribute("aria-label")).toBe("anhhh30 · 400 ticket. Mở danh sách nguồn.");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("tooltip")).toBeNull();
  });

  it("phòng chưa khai kết luận (groups rỗng) ⇒ chỉ còn cột Tổng", () => {
    render(<MonitorTable monitors={[{ monitor: "anhhh30", total: 5, groups: {} }]} onOpen={vi.fn()} />);
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Monitor", "Tổng"]);
    expect(screen.getByTestId("monitor-total-anhhh30").textContent).toBe("5");
  });

  it("null hoặc thiếu ⇒ 'Chưa cấu hình', không hiện 0; kỳ không có ticket ⇒ nói rõ", () => {
    const { rerender } = render(<MonitorTable monitors={null} onOpen={vi.fn()} />);
    expect(screen.getByText("Chưa cấu hình")).toBeTruthy();
    rerender(<MonitorTable monitors={undefined} onOpen={vi.fn()} />);
    expect(screen.getByText("Chưa cấu hình")).toBeTruthy();
    rerender(<MonitorTable monitors={[]} onOpen={vi.fn()} />);
    expect(screen.queryByText("Chưa cấu hình")).toBeNull();
    expect(screen.getByText("Chưa có ticket nào trong kỳ này.")).toBeTruthy();
  });
});
