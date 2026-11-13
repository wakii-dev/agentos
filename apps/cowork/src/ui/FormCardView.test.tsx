/**
 * The `form` card on the shared ui-v2 primitives (spec run-form-options-datepicker
 * T-6): option hints beside each choice (R-2) and the design-system DatePicker for
 * `date` fields (R-4). Submission shape is unchanged — covered here end to end.
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FormCard } from "../cards";
import { FormCardView } from "./FormCardView";

vi.mock("../ipc", () => ({ runPickUpload: vi.fn(), sampleDownload: vi.fn() }));
import { sampleDownload } from "../ipc";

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

describe("FormCardView — saved sample file (run-input-sample-file R-5)", () => {
  const SAMPLE = { workflow_id: "wf_hr07a", input_name: "contract_list", version: 2, filename: "mau-danh-sach.xlsx" };
  const fileCard = (sample?: typeof SAMPLE): FormCard => ({
    ...CARD, fields: [{
      name: "contract_list", type: "file", label: "Danh sách ký", required: true,
      ...(sample ? { sample } : {}),
    }],
  });

  it("shows 'Tải file mẫu' named by the file, and the host opens it by ids only", async () => {
    vi.mocked(sampleDownload).mockResolvedValue(undefined);
    const onSubmit = vi.fn();
    render(<FormCardView card={fileCard(SAMPLE)} disabled={false} onSubmit={onSubmit} />);
    const button = screen.getByRole("button", { name: "Tải file mẫu mau-danh-sach.xlsx cho Danh sách ký" });
    expect(button.textContent).toBe("Tải file mẫu");
    fireEvent.click(button);
    await waitFor(() => expect(sampleDownload).toHaveBeenCalledWith(SAMPLE));
    // R-3: the sample never becomes the run's file — the field stays empty.
    expect(screen.getByTestId("field-contract_list")).toHaveProperty("value", "");
    fireEvent.click(screen.getByTestId("form-submit"));
    expect(screen.getByTestId("form-errors").textContent).toMatch(/Thiếu danh sách ký/);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("no saved sample ⇒ no button", () => {
    render(<FormCardView card={fileCard()} disabled={false} onSubmit={vi.fn()} />);
    expect(screen.queryByTestId("field-contract_list-sample")).toBeNull();
    expect(screen.getByTestId("field-contract_list-pick")).toBeTruthy();
  });

  it.each([
    ["status_404:not_found", /File mẫu không còn nữa/],
    ["status_403:forbidden", /chưa có quyền tải file mẫu/],
    ["not_authenticated", /đăng nhập lại/],
    ["sample_download:insecure_url", /Chưa tải được file mẫu/],
  ])("a host error %s becomes a short Vietnamese message", async (code, text) => {
    vi.mocked(sampleDownload).mockRejectedValue(code);
    render(<FormCardView card={fileCard(SAMPLE)} disabled={false} onSubmit={vi.fn()} />);
    fireEvent.click(screen.getByTestId("field-contract_list-sample"));
    expect(await screen.findByText(text)).toBeTruthy();
  });
});
