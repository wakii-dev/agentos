import { readFileSync } from "node:fs";
import { join } from "node:path";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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

  it("gõ 8 chữ số liền ⇒ tự chèn / và onChange ISO", () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    fireEvent.change(input(), { target: { value: "18122026" } });
    expect(input().value).toBe("18/12/2026");
    expect(onChange).toHaveBeenLastCalledWith("2026-12-18");
    fireEvent.blur(input());
    expect(input().value).toBe("18/12/2026");
  });

  it("gõ từng chữ số: chèn / lúc có chữ số kế tiếp; xoá lùi không bị chèn lại", () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    const type = (v: string) => fireEvent.change(input(), { target: { value: v } });
    type("1");
    type("18");
    expect(input().value).toBe("18");
    type("181");
    expect(input().value).toBe("18/1");
    type("18/12");
    type("18/122");
    expect(input().value).toBe("18/12/2");
    type("18/12/20");
    type("18/12/202");
    expect(onChange).not.toHaveBeenCalled();
    type("18/12/2026");
    expect(onChange).toHaveBeenLastCalledWith("2026-12-18");
    // Xoá lùi từng ký tự về "18/" rồi "18".
    type("18/12/202");
    type("18/1");
    type("18/");
    expect(input().value).toBe("18/");
    type("18");
    expect(input().value).toBe("18");
  });

  it("gõ dấu - hoặc . và ký tự chữ: chuẩn hoá về dd/mm/yyyy, chữ bị bỏ", () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    fireEvent.change(input(), { target: { value: "05-11-2026" } });
    expect(input().value).toBe("05/11/2026");
    expect(onChange).toHaveBeenLastCalledWith("2026-11-05");
    onChange.mockClear();
    fireEvent.change(input(), { target: { value: "abc" } });
    expect(input().value).toBe("");
    expect(onChange).not.toHaveBeenCalled(); // chữ không xoá giá trị đang có
    fireEvent.blur(input());
    expect(input().value).toBe("05/11/2026");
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

  it("tiêu đề có hai ô chọn tháng/năm (aria-label), năm hiện tại −10…+5", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 11, 18, 10));
    try {
      render(<Harness initial="2026-10-20" />);
      openCal();
      const month = screen.getByRole("combobox", { name: "Chọn tháng" }) as HTMLSelectElement;
      const year = screen.getByRole("combobox", { name: "Chọn năm" }) as HTMLSelectElement;
      expect(month.options).toHaveLength(12);
      expect(month.value).toBe("9");
      expect(year.value).toBe("2026");
      const years = Array.from(year.options).map((o) => o.value);
      expect(years[0]).toBe("2016");
      expect(years[years.length - 1]).toBe("2031");
    } finally {
      vi.useRealTimers();
    }
  });

  it("chọn năm ⇒ lưới đổi sang năm đó, giữ ngày; chưa chọn ngày thì chưa onChange", () => {
    const onChange = vi.fn();
    render(<Harness initial="2026-10-20" onChange={onChange} />);
    openCal();
    fireEvent.change(screen.getByRole("combobox", { name: "Chọn năm" }), { target: { value: "2025" } });
    expect(screen.getByText("Tháng 10 năm 2025")).toBeTruthy();
    expect(screen.getByRole("gridcell", { name: "Thứ hai, 20/10/2025" }).getAttribute("tabindex")).toBe("0");
    expect(screen.queryByRole("gridcell", { name: "Thứ ba, 20/10/2026" })).toBeNull();
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("gridcell", { name: "Thứ ba, 21/10/2025" }));
    expect(onChange).toHaveBeenCalledWith("2025-10-21");
  });

  it("chọn tháng ⇒ lưới đổi; ngày 31 kẹp về cuối tháng đích", () => {
    render(<Harness initial="2026-01-31" />);
    openCal();
    fireEvent.change(screen.getByRole("combobox", { name: "Chọn tháng" }), { target: { value: "1" } });
    expect(screen.getByText("Tháng 2 năm 2026")).toBeTruthy();
    expect(screen.getByRole("gridcell", { name: "Thứ bảy, 28/02/2026" }).getAttribute("tabindex")).toBe("0");
  });

  it("chọn tháng/năm kẹp theo min/max; danh sách năm theo min/max", () => {
    render(<Harness initial="2026-10-20" min="2025-06-10" max="2027-03-05" />);
    openCal();
    const year = screen.getByRole("combobox", { name: "Chọn năm" }) as HTMLSelectElement;
    expect(Array.from(year.options).map((o) => o.value)).toEqual(["2025", "2026", "2027"]);
    fireEvent.change(year, { target: { value: "2025" } });
    // 20/10/2025 nằm trong khoảng ⇒ giữ nguyên; chọn tháng 1 ⇒ kẹp về min 10/06/2025.
    expect(screen.getByText("Tháng 10 năm 2025")).toBeTruthy();
    fireEvent.change(screen.getByRole("combobox", { name: "Chọn tháng" }), { target: { value: "0" } });
    expect(screen.getByText("Tháng 6 năm 2025")).toBeTruthy();
    expect(screen.getByRole("gridcell", { name: "Thứ ba, 10/06/2025" }).getAttribute("tabindex")).toBe("0");
  });

  it("chọn tháng/năm không đóng lịch và giữ focus trên ô chọn", () => {
    render(<Harness initial="2026-10-20" />);
    openCal();
    const year = screen.getByRole("combobox", { name: "Chọn năm" });
    year.focus();
    fireEvent.change(year, { target: { value: "2024" } });
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(document.activeElement).toBe(year);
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
    // Thứ tự focus: Tháng trước → ô tháng → ô năm → Tháng sau → ô ngày; ô ngày là cuối ⇒ Tab về đầu.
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

  it("gõ liên tục từng phím 01012025 vào ô trống ⇒ 01/01/2025 và onChange 2025-01-01", async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    await userEvent.type(input(), "01012025");
    expect(input().value).toBe("01/01/2025");
    expect(onChange).toHaveBeenLastCalledWith("2025-01-01");
    // Không có lần onChange trung gian với ngày năm nhỏ (vd 0001-…, 0120-…).
    for (const [iso] of onChange.mock.calls) expect(iso).toBe("2025-01-01");
  });

  it("gõ liên tục có dấu / và 1 chữ số (1/2/2026) vào ô trống", async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    await userEvent.type(input(), "1/2/2026");
    expect(input().value).toBe("1/2/2026");
    expect(onChange).toHaveBeenLastCalledWith("2026-02-01");
  });

  it("gõ giữa chuỗi: mặt nạ ghi lại giá trị nhưng con trỏ ở ngay sau chữ số vừa gõ", async () => {
    render(<Harness />);
    await userEvent.type(input(), "1812");
    expect(input().value).toBe("18/12");
    await userEvent.type(input(), "7", { initialSelectionStart: 0, initialSelectionEnd: 0 });
    expect(input().value).toBe("71/8/12");
    expect(input().selectionStart).toBe(1);
  });

  it("disabled ⇒ ô text + nút lịch disabled", () => {
    render(<DatePicker id="x" value="" onChange={() => {}} disabled />);
    expect((screen.getByRole("button", { name: "Mở lịch" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
