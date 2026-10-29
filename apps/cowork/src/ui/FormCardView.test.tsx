/**
 * The `form` card on the shared ui-v2 primitives (spec run-form-options-datepicker
 * T-6): option hints beside each choice (R-2) and the design-system DatePicker for
 * `date` fields (R-4). Submission shape is unchanged — covered here end to end.
 */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FormCard } from "../cards";
import { FormCardView } from "./FormCardView";

vi.mock("../ipc", () => ({ runPickUpload: vi.fn() }));

afterEach(cleanup);

const CARD: FormCard = {
  card: "form", form_id: "workflow:wf_leave", turn_id: "t", plan_hash: "sha256:1",
  title: "Xin nghỉ phép", submit_label: "Chạy",
  fields: [
    { name: "start_date", type: "date", label: "Từ ngày", required: true, value: "2026-10-20" },
    {
      name: "leave_type", type: "enum", label: "Loại phép", required: true, value: "Phép năm",
      values: ["Phép năm", "Phép ốm", "Không lương"],
      value_hints: ["tối đa 12 ngày", null, "tối đa 30 ngày"],
    },
    { name: "kind", type: "enum", label: "Hình thức", required: true, value: "a", values: ["a", "b"] },
  ],
  advanced: [],
};

const show = () => {
  const onSubmit = vi.fn();
  render(<FormCardView card={CARD} disabled={false} onSubmit={onSubmit} />);
  return onSubmit;
};

describe("FormCardView — option hints (R-2)", () => {
  it("shows the hint beside the label and keeps the bare label as the option value", () => {
    show();
    const options = Array.from(
      (screen.getByTestId("field-leave_type") as HTMLSelectElement).options,
    ).map((o) => [o.value, o.textContent]);
    expect(options).toEqual([
      ["Phép năm", "Phép năm · tối đa 12 ngày"],
      ["Phép ốm", "Phép ốm"],
      ["Không lương", "Không lương · tối đa 30 ngày"],
    ]);
    // Without `value_hints` nothing changes.
    expect(
      Array.from((screen.getByTestId("field-kind") as HTMLSelectElement).options).map((o) => o.textContent),
    ).toEqual(["a", "b"]);
  });
});

describe("FormCardView — date field (R-4)", () => {
  it("renders the design-system DatePicker instead of a native date input", () => {
    show();
    const text = document.getElementById("field-start_date") as HTMLInputElement;
    expect(text.type).toBe("text");
    expect(text.value).toBe("20/10/2026");
    expect(screen.getByLabelText("Từ ngày *")).toBe(text);
    expect(screen.getByRole("button", { name: "Mở lịch" })).toBeTruthy();
    expect(document.querySelector('input[type="date"]')).toBeNull();
    // The ISO value still rides under the field's name/test id.
    expect(screen.getByTestId("field-start_date")).toHaveProperty("value", "2026-10-20");
  });

  it("submits ISO after typing dd/MM/yyyy or picking a day from the calendar", () => {
    const onSubmit = show();
    const text = document.getElementById("field-start_date") as HTMLInputElement;
    fireEvent.change(text, { target: { value: "05/11/2026" } });
    expect(screen.getByTestId("field-start_date")).toHaveProperty("value", "2026-11-05");

    fireEvent.click(screen.getByRole("button", { name: "Mở lịch" }));
    const dialog = screen.getByRole("dialog", { name: "Chọn ngày" });
    fireEvent.click(dialog.querySelector('[data-iso="2026-11-12"]') as HTMLElement);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(text.value).toBe("12/11/2026");

    fireEvent.click(screen.getByTestId("form-submit"));
    expect(onSubmit).toHaveBeenCalledWith(
      CARD,
      expect.objectContaining({ start_date: "2026-11-12", leave_type: "Phép năm" }),
    );
  });

  it("blocks submit with the Vietnamese message when the date is cleared", () => {
    const onSubmit = show();
    fireEvent.change(document.getElementById("field-start_date") as HTMLInputElement, { target: { value: "" } });
    fireEvent.click(screen.getByTestId("form-submit"));
    expect(screen.getByTestId("form-errors").textContent).toMatch(/Thiếu từ ngày/);
    expect(onSubmit).not.toHaveBeenCalled();
  });
});
