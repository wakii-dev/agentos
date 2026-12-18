import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { TimingCard } from "@/components/insights/TimingCard";
import type { TimingBlock } from "@/lib/insightsTicketsApi";

const BLOCK: TimingBlock = {
  total: { avg_seconds: 5400, count: 300 },
  statuses: [
    { status: "Confirm", avg_seconds: 60, count: 300 },
    { status: "In Progress", avg_seconds: 3600, count: 280 },
    { status: "unknown", avg_seconds: 90000, count: 3 },
  ],
};

describe("TimingCard (R-21)", () => {
  it("vẽ thanh xếp chồng theo trạng thái được chuyển tới, rộng theo giờ trung bình; Tổng không có đoạn", () => {
    const onOpen = vi.fn();
    render(<TimingCard block={BLOCK} onOpen={onOpen} />);
    expect(screen.getByTestId("timing-bar").getAttribute("aria-label")).toBe("Thời gian trung bình theo trạng thái được chuyển tới");
    expect(screen.getByTestId("timing-seg-In Progress").style.flexGrow).toBe("3600");
    expect(screen.getByTestId("timing-seg-unknown").textContent).toBe("25:00");   // đoạn đủ rộng in giờ:phút
    expect(screen.getByTestId("timing-seg-Confirm").textContent).toBe("");         // 60 s: quá hẹp, chỉ rê chuột
    expect(screen.getByTestId("timing-seg-unknown").className).toContain("bg-muted");
    expect(screen.queryByTestId("timing-seg-total")).toBeNull();
    expect(screen.getByTestId("timing-seg-In Progress").getAttribute("aria-label"))
      .toBe("In Progress · trung bình 1:00 (giờ:phút) · 280 ticket. Mở danh sách nguồn.");
    fireEvent.click(screen.getByTestId("timing-seg-In Progress"));
    expect(onOpen).toHaveBeenCalledWith({ metric: "timing", value: "In Progress", period: "current" });
  });

  it("chưa có số trung bình (null) ⇒ không vẽ đoạn cho dòng đó", () => {
    render(<TimingCard block={{ total: { avg_seconds: null, count: 0 }, statuses: [{ status: "Confirm", avg_seconds: null, count: 0 }, { status: "Testing", avg_seconds: 120, count: 2 }] }} onOpen={vi.fn()} />);
    expect(screen.queryByTestId("timing-seg-Confirm")).toBeNull();
    expect(screen.getByTestId("timing-seg-Testing")).toBeTruthy();
    expect(screen.getByTestId("timing-status-Confirm-avg").textContent).toBe("—");
  });

  it("hiện thời gian trung bình giờ:phút và số ticket của Tổng và từng trạng thái", () => {
    render(<TimingCard block={BLOCK} onOpen={vi.fn()} />);
    expect(screen.getByTestId("block-timing").textContent).toContain("Thời gian xử lý tự động");
    expect(screen.getByTestId("timing-total-avg").textContent).toBe("1:30");
    expect(screen.getByTestId("timing-total").textContent).toContain("300 ticket");
    expect(screen.getByTestId("timing-status-Confirm-avg").textContent).toBe("0:01");
    expect(screen.getByTestId("timing-status-In Progress-avg").textContent).toBe("1:00");
    // giờ có thể quá 24: 90000 giây = 25:00
    expect(screen.getByTestId("timing-status-unknown-avg").textContent).toBe("25:00");
    expect(screen.getByTestId("timing-status-unknown").textContent).toContain("Không rõ trạng thái");
    expect(screen.getByTestId("timing-status-In Progress").textContent).toContain("280 ticket");
  });

  it("bấm Tổng ⇒ value 'total'; bấm một trạng thái ⇒ value là tên trạng thái (mã 'unknown' giữ nguyên để gọi API)", () => {
    const onOpen = vi.fn();
    render(<TimingCard block={BLOCK} onOpen={onOpen} />);
    fireEvent.click(screen.getByTestId("timing-total"));
    fireEvent.click(screen.getByTestId("timing-status-In Progress"));
    fireEvent.click(screen.getByTestId("timing-status-unknown"));
    expect(onOpen.mock.calls.map((c) => c[0])).toEqual([
      { metric: "timing", value: "total", period: "current" },
      { metric: "timing", value: "In Progress", period: "current" },
      { metric: "timing", value: "unknown", period: "current" },
    ]);
  });

  it("rê chuột / focus hiện tooltip có thời gian và số ticket; aria-label đủ nghĩa", () => {
    render(<TimingCard block={BLOCK} onOpen={vi.fn()} />);
    fireEvent.mouseEnter(screen.getByTestId("timing-total"));
    expect(screen.getByRole("tooltip").textContent).toBe("Tổng (tới lần chuyển cuối) · trung bình 1:30 (giờ:phút) · 300 ticket");
    expect(screen.getByTestId("timing-total").getAttribute("aria-label")).toContain("Mở danh sách nguồn.");
    fireEvent.mouseLeave(screen.getByTestId("timing-total"));
    fireEvent.focus(screen.getByTestId("timing-status-Confirm"));
    expect(screen.getByRole("tooltip").textContent).toBe("Confirm · trung bình 0:01 (giờ:phút) · 300 ticket");
  });

  it("timing = null (phòng chưa khai việc chuyển trạng thái) hoặc thiếu ⇒ 'Chưa cấu hình', không hiện 0:00", () => {
    const { rerender } = render(<TimingCard block={null} onOpen={vi.fn()} />);
    expect(screen.getByText("Chưa cấu hình")).toBeTruthy();
    expect(screen.queryByTestId("timing-total")).toBeNull();
    rerender(<TimingCard block={undefined} onOpen={vi.fn()} />);
    expect(screen.getByText("Chưa cấu hình")).toBeTruthy();
  });

  it("đã cấu hình nhưng chưa ticket nào được chuyển ⇒ nói rõ, khác với 'Chưa cấu hình'", () => {
    render(<TimingCard block={{ total: { avg_seconds: null, count: 0 }, statuses: [] }} onOpen={vi.fn()} />);
    expect(screen.queryByText("Chưa cấu hình")).toBeNull();
    expect(screen.getByText("Chưa có ticket nào được Nhân viên số chuyển trạng thái trong kỳ này.")).toBeTruthy();
    expect(screen.queryByTestId("timing-total")).toBeNull();
  });

  it("trung bình null (chưa có số) ⇒ ghi '—', không bịa 0:00", () => {
    render(<TimingCard block={{ total: { avg_seconds: null, count: 0 }, statuses: [{ status: "Confirm", avg_seconds: 120, count: 2 }] }} onOpen={vi.fn()} />);
    expect(screen.getByTestId("timing-total-avg").textContent).toBe("—");
    expect(screen.getByTestId("timing-status-Confirm-avg").textContent).toBe("0:02");
  });
});
