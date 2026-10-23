import { fireEvent, render, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { TimeWheel } from "./TimeWheel";

describe("TimeWheel", () => {
  it("render hai cột giờ/phút + đánh dấu giá trị đang chọn", () => {
    const { container } = render(<TimeWheel value="08:00" onChange={() => {}} />);
    const q = within(container);
    expect(q.getByTestId("teach-time-wheel")).toBeTruthy();
    expect(q.getByTestId("time-wheel-hour")).toBeTruthy();
    expect(q.getByTestId("time-wheel-minute")).toBeTruthy();
    expect(q.getByTestId("time-wheel-hour-08").getAttribute("aria-selected")).toBe("true");
    expect(q.getByTestId("time-wheel-minute-00").getAttribute("aria-selected")).toBe("true");
  });

  it("bấm giờ phát HH:MM giữ nguyên phút", () => {
    const onChange = vi.fn();
    const { container } = render(<TimeWheel value="08:00" onChange={onChange} />);
    fireEvent.click(within(container).getByTestId("time-wheel-hour-09"));
    expect(onChange).toHaveBeenCalledWith("09:00");
  });

  it("bấm phút phát HH:MM giữ nguyên giờ", () => {
    const onChange = vi.fn();
    const { container } = render(<TimeWheel value="08:00" onChange={onChange} />);
    fireEvent.click(within(container).getByTestId("time-wheel-minute-30"));
    expect(onChange).toHaveBeenCalledWith("08:30");
  });

  it("phím ↓ trên cột giờ tăng sang giờ kế", () => {
    const onChange = vi.fn();
    const { container } = render(<TimeWheel value="08:00" onChange={onChange} />);
    fireEvent.keyDown(within(container).getByTestId("time-wheel-hour"), { key: "ArrowDown" });
    expect(onChange).toHaveBeenCalledWith("09:00");
  });

  it("phút lẻ (không bội 5) nắn về mốc gần nhất khi hiển thị", () => {
    const { container } = render(<TimeWheel value="08:07" onChange={() => {}} />);
    // 07' gần 05' nhất → cột phút đánh dấu 05.
    expect(
      within(container).getByTestId("time-wheel-minute-05").getAttribute("aria-selected"),
    ).toBe("true");
  });
});
