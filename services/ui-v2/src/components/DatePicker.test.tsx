import { readFileSync } from "node:fs";
import { join } from "node:path";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { DatePicker, TextInput as TextInputFromUi } from "@/components/ui";
import { TextInput as TextInputDirect } from "@/components/TextInput";

describe("design-system: không import vòng ui ⇄ DatePicker", () => {
  it("DatePicker.tsx không import từ @/components/ui", () => {
    const src = readFileSync(join(process.cwd(), "src/components/DatePicker.tsx"), "utf8");
    expect(src).not.toContain('from "@/components/ui"');
  });

  it("TextInput re-export từ ui là cùng một hàm", () => {
    expect(TextInputFromUi).toBe(TextInputDirect);
  });
});

function Harness(props: { initial?: string; min?: string; max?: string; onChange?: (v: string) => void }) {
  const [v, setV] = useState(props.initial ?? "");
  return (
    <>
      <label htmlFor="d">Từ ngày</label>
      <DatePicker
        id="d"
        value={v}
        min={props.min}
        max={props.max}
        onChange={(n) => {
          setV(n);
          props.onChange?.(n);
        }}
      />
      <button type="button">ngoài</button>
    </>
  );
}

const input = () => screen.getByLabelText("Từ ngày") as HTMLInputElement;
const openCal = () => fireEvent.click(screen.getByRole("button", { name: "Mở lịch" }));

describe("DatePicker", () => {
  it("giá trị ISO hiển thị dd/MM/yyyy", () => {
    render(<Harness initial="2026-10-20" />);
    expect(input().value).toBe("20/10/2026");
    // Gõ tay cần phím "/" — bàn phím `inputmode=numeric` trên iOS không có ⇒ không ép kiểu bàn phím.
    expect(input().getAttribute("inputmode")).toBeNull();
    expect(input().type).toBe("text");
  });

  it("gõ tay hợp lệ ⇒ onChange ISO; xoá ⇒ \"\"", () => {
    const onChange = vi.fn();
    render(<Harness initial="2026-10-20" onChange={onChange} />);
    fireEvent.change(input(), { target: { value: "05/11/2026" } });
    expect(onChange).toHaveBeenLastCalledWith("2026-11-05");
    fireEvent.change(input(), { target: { value: "" } });
    expect(onChange).toHaveBeenLastCalledWith("");
  });

  it("gõ không hợp lệ ⇒ không gọi onChange, blur trả về giá trị cũ", () => {
    const onChange = vi.fn();
    render(<Harness initial="2026-10-20" onChange={onChange} />);
    fireEvent.change(input(), { target: { value: "31/02/2026" } });
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.blur(input());
    expect(input().value).toBe("20/10/2026");
  });

  it("mở lịch: dialog/grid/gridcell + aria", () => {
    render(<Harness initial="2026-10-20" />);
    openCal();
    const dialog = screen.getByRole("dialog", { name: "Chọn ngày" });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(screen.getByRole("grid")).toBeTruthy();
    expect(screen.getAllByRole("gridcell")).toHaveLength(42);
    const cell = screen.getByRole("gridcell", { name: "Thứ ba, 20/10/2026" });
    expect(cell.getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(cell);
    expect(screen.getByRole("button", { name: "Tháng trước" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Tháng sau" })).toBeTruthy();
    expect(screen.getByText("Tháng 10 năm 2026")).toBeTruthy();
  });

  it("hôm nay có aria-current=date", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 29, 10));
    try {
      render(<Harness />);
      openCal();
      const cell = screen.getByRole("gridcell", { name: "Thứ năm, 29/10/2026" });
      expect(cell.getAttribute("aria-current")).toBe("date");
    } finally {
      vi.useRealTimers();
    }
  });

  it("chọn ngày ⇒ onChange ISO + đóng + focus về ô text", () => {
    const onChange = vi.fn();
    render(<Harness initial="2026-10-20" onChange={onChange} />);
    openCal();
    fireEvent.click(screen.getByRole("gridcell", { name: "Thứ năm, 22/10/2026" }));
    expect(onChange).toHaveBeenCalledWith("2026-10-22");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(input().value).toBe("22/10/2026");
    expect(document.activeElement).toBe(input());
  });

  it("ArrowRight đổi focus; Enter chọn", () => {
    const onChange = vi.fn();
    render(<Harness initial="2026-10-20" onChange={onChange} />);
    openCal();
    fireEvent.keyDown(document.activeElement!, { key: "ArrowRight" });
    expect(document.activeElement?.getAttribute("aria-label")).toBe("Thứ tư, 21/10/2026");
    fireEvent.keyDown(document.activeElement!, { key: "PageDown" });
    expect(screen.getByText("Tháng 11 năm 2026")).toBeTruthy();
    expect(document.activeElement?.getAttribute("aria-label")).toBe("Thứ bảy, 21/11/2026");
    fireEvent.keyDown(document.activeElement!, { key: "Enter" });
    expect(onChange).toHaveBeenCalledWith("2026-11-21");
  });

  it("Esc đóng + focus về nút lịch", () => {
    render(<Harness initial="2026-10-20" />);
    openCal();
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Mở lịch" }));
  });

  it("click ngoài đóng", () => {
    render(<Harness initial="2026-10-20" />);
    openCal();
    fireEvent.mouseDown(screen.getByRole("button", { name: "ngoài" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Tab/Shift+Tab xoay trong popover", () => {
    render(<Harness initial="2026-10-20" />);
    openCal();
    const prev = screen.getByRole("button", { name: "Tháng trước" });
    const cell = screen.getByRole("gridcell", { name: "Thứ ba, 20/10/2026" });
    // Thứ tự focus: Tháng trước → Tháng sau → ô ngày; ô ngày là cuối ⇒ Tab về đầu.
    fireEvent.keyDown(cell, { key: "Tab" });
    expect(document.activeElement).toBe(prev);
    fireEvent.keyDown(prev, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(cell);
  });

  it("ngoài min/max: aria-disabled, click không chọn, phím kẹp biên", () => {
    const onChange = vi.fn();
    render(<Harness initial="2026-10-20" min="2026-10-10" max="2026-10-25" onChange={onChange} />);
    openCal();
    const before = screen.getByRole("gridcell", { name: "Thứ sáu, 09/10/2026" });
    const after = screen.getByRole("gridcell", { name: "Thứ hai, 26/10/2026" });
    expect(before.getAttribute("aria-disabled")).toBe("true");
    expect(after.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(after);
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeTruthy();
    fireEvent.keyDown(document.activeElement!, { key: "End" });
    expect(document.activeElement?.getAttribute("aria-label")).toBe("Chủ nhật, 25/10/2026");
    fireEvent.keyDown(document.activeElement!, { key: "ArrowRight" });
    expect(document.activeElement?.getAttribute("aria-label")).toBe("Chủ nhật, 25/10/2026");
  });

  it("gõ tay ngày ngoài min/max ⇒ không gọi onChange", () => {
    const onChange = vi.fn();
    render(<Harness initial="2026-10-20" min="2026-10-10" onChange={onChange} />);
    fireEvent.change(input(), { target: { value: "01/10/2026" } });
    expect(onChange).not.toHaveBeenCalled();
  });

  it("disabled ⇒ ô text + nút lịch disabled", () => {
    render(<DatePicker id="x" value="" onChange={() => {}} disabled />);
    expect((screen.getByRole("button", { name: "Mở lịch" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
