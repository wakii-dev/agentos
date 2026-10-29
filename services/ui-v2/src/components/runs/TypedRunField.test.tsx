/**
 * Ô form chạy có kiểu — nhánh danh sách chọn ba nguồn + DatePicker cho `date`
 * (spec run-form-options-datepicker R-1…R-4).
 */
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { TypedRunField, choiceText, type TypedRunFieldProps } from "@/components/runs/TypedRunField";
import { fieldError, type RunFieldValue } from "@/components/runs/runFormModel";
import type { WorkflowInput } from "@/lib/types";

const SOURCED: WorkflowInput = {
  name: "leave_type", label: "Loại phép", type: "string", required: true,
  "x-agentos-options-from": { server: "lc-leave", tool: "getLeaveTypes" },
};
const CHOICES = [
  { value: "ODY", label: "Phép năm", hint: "tối đa 12 ngày" },
  { value: "SIC", label: "Nghỉ ốm", hint: null },
];

function Harness(props: Partial<TypedRunFieldProps> & { input: WorkflowInput; onChange?: (v: RunFieldValue) => void }) {
  const [value, setValue] = useState<RunFieldValue | undefined>(props.value);
  return (
    <TypedRunField
      {...props}
      value={value}
      error={props.error ?? null}
      onChange={(next) => { setValue(next); props.onChange?.(next); }}
    />
  );
}

describe("TypedRunField — danh sách chọn", () => {
  it("ô có nguồn + danh sách đã nạp ⇒ <select>, chữ lựa chọn = nhãn · hint; chọn ⇒ onChange(value)", () => {
    const onChange = vi.fn();
    render(<Harness input={SOURCED} options={{ choices: CHOICES, error: null, loading: false }} onChange={onChange} />);
    const select = screen.getByLabelText("Loại phép") as HTMLSelectElement;
    expect(select.tagName).toBe("SELECT");
    expect(select.disabled).toBe(false);
    expect(screen.getByRole("option", { name: "Phép năm · tối đa 12 ngày" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "Nghỉ ốm" })).toBeTruthy();
    fireEvent.change(select, { target: { value: "ODY" } });
    expect(onChange).toHaveBeenCalledWith("ODY");
    expect(choiceText(CHOICES[0])).toBe("Phép năm · tối đa 12 ngày");
  });

  it("đang nạp ⇒ select khoá, aria-busy, chữ 'Đang lấy danh sách…'", () => {
    render(<Harness input={SOURCED} options={{ choices: [], error: null, loading: true }} />);
    const select = screen.getByLabelText("Loại phép") as HTMLSelectElement;
    expect(select.disabled).toBe(true);
    expect(select.getAttribute("aria-busy")).toBe("true");
    expect(screen.getByRole("option", { name: "Đang lấy danh sách…" })).toBeTruthy();
  });

  it("lỗi ⇒ role=alert + nút Thử lại gọi onRetry; select khoá, không có ô chữ", () => {
    const onRetry = vi.fn();
    render(<Harness input={SOURCED} options={{ choices: [], error: "Em chưa lấy được danh sách.", loading: false, onRetry }} />);
    const select = screen.getByLabelText("Loại phép") as HTMLSelectElement;
    expect(select.tagName).toBe("SELECT");
    expect(select.disabled).toBe(true);
    expect(screen.getByRole("alert").textContent).toBe("Em chưa lấy được danh sách.");
    expect(select.getAttribute("aria-describedby")).toContain("run-leave_type-options-error");
    fireEvent.click(screen.getByRole("button", { name: "Thử lại lấy danh sách Loại phép" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("ô có nguồn nhưng chưa được truyền options ⇒ vẫn là select rỗng, KHÔNG rơi về ô chữ", () => {
    render(<Harness input={SOURCED} />);
    expect(screen.getByLabelText("Loại phép").tagName).toBe("SELECT");
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("lựa chọn tĩnh (thẻ chat: input.choices) ⇒ select có hint, không cần options", () => {
    render(<Harness input={{ name: "leave_type", label: "Loại phép", type: "enum", required: true,
      values: ["Phép năm", "Nghỉ ốm"],
      choices: [{ value: "Phép năm", label: "Phép năm", hint: "tối đa 12 ngày" }, { value: "Nghỉ ốm", label: "Nghỉ ốm", hint: null }] }} />);
    expect(screen.getByRole("option", { name: "Phép năm · tối đa 12 ngày" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "Nghỉ ốm" })).toBeTruthy();
  });

  it("enum thuần (values) ⇒ select như cũ, không hint", () => {
    render(<Harness input={{ name: "branch", label: "Chi nhánh", type: "enum", required: true, values: ["HN", "DN"] }} />);
    expect(screen.getByLabelText("Chi nhánh").tagName).toBe("SELECT");
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["— Chọn —", "HN", "DN"]);
  });

  it("không nguồn, không enum ⇒ ô chữ như cũ", () => {
    render(<Harness input={{ name: "note", label: "Ghi chú", type: "text" }} />);
    expect((screen.getByLabelText("Ghi chú") as HTMLInputElement).type).toBe("text");
  });
});

describe("TypedRunField — ngày", () => {
  it("type=date ⇒ DatePicker (cùng id/label, nút Mở lịch, hiển thị dd/MM/yyyy, giá trị ISO ra)", () => {
    const onChange = vi.fn();
    render(<Harness input={{ name: "date_from", label: "Từ ngày", type: "date", required: true }} value="2026-10-20"
      error="Sai định dạng." onChange={onChange} />);
    const input = screen.getByLabelText("Từ ngày") as HTMLInputElement;
    expect(input.value).toBe("20/10/2026");
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(input.getAttribute("aria-describedby")).toBe("run-date_from-error");
    expect(screen.getByRole("button", { name: "Mở lịch" })).toBeTruthy();
    fireEvent.change(input, { target: { value: "05/11/2026" } });
    expect(onChange).toHaveBeenLastCalledWith("2026-11-05");
  });

  it("type=datetime giữ ô native datetime-local", () => {
    render(<Harness input={{ name: "at", label: "Thời điểm", type: "datetime" }} />);
    expect((screen.getByLabelText("Thời điểm") as HTMLInputElement).type).toBe("datetime-local");
  });
});

describe("fieldError với ô có danh sách", () => {
  const loaded = { choices: CHOICES, error: null, loading: false };
  it("giá trị phải nằm trong danh sách đã nạp", () => {
    expect(fieldError(SOURCED, "ODY", loaded)).toBeNull();
    expect(fieldError(SOURCED, "XXX", loaded)).toBe("Giá trị không nằm trong danh sách cho phép.");
    expect(fieldError(SOURCED, "", loaded)).toBe("Bắt buộc nhập.");
  });
  it("chưa có danh sách: ô bắt buộc báo 'Chưa có danh sách để chọn.'; ô tuỳ chọn trống thì không lỗi", () => {
    expect(fieldError(SOURCED, "", { choices: [], error: "lỗi", loading: false })).toBe("Chưa có danh sách để chọn.");
    expect(fieldError(SOURCED, "")).toBe("Chưa có danh sách để chọn.");
    expect(fieldError({ ...SOURCED, required: false }, "", { choices: [], error: null, loading: true })).toBeNull();
    expect(fieldError({ ...SOURCED, required: false }, "ODY", { choices: [], error: null, loading: true })).toBe("Chưa có danh sách để chọn.");
  });
  it("lựa chọn tĩnh của thẻ chat (value = nhãn) dùng được không cần truyền choices", () => {
    const input: WorkflowInput = { name: "leave_type", type: "enum", required: true, values: ["Phép năm"],
      choices: [{ value: "Phép năm", label: "Phép năm", hint: "tối đa 12 ngày" }] };
    expect(fieldError(input, "Phép năm")).toBeNull();
    expect(fieldError(input, "Khác")).toBe("Giá trị không nằm trong danh sách cho phép.");
  });
});
