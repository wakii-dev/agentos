import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { WorkflowRunPage } from "@/pages/WorkflowRun";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/http";
import type { WorkflowDetail, WorkflowInput } from "@/lib/types";

vi.mock("@/lib/api", () => ({ api: { getWorkflow: vi.fn(), uploadRunFile: vi.fn(), runWorkflow: vi.fn() } }));

function workflow(inputs: WorkflowInput[]): WorkflowDetail {
  return { id: "wf_1", name: "Quy trình", description: "", domain: "", status: "active",
    scheduled: false, schedule: null, steps: [], inputs, required_sessions: [], pending_recordings: [], updated_at: null };
}

function renderRun() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter([
    { path: "/workflows/:id/run", element: <WorkflowRunPage /> },
    { path: "/runs/:id", element: <div>Run started</div> },
  ], { initialEntries: ["/workflows/wf_1/run"] });
  render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>);
}

/** Các ô `WorkflowInput` mà server sinh từ schema tham số (`recording_params.workflow_inputs`). */
const TYPED: WorkflowInput[] = [
  { name: "date_from", label: "Từ ngày", type: "date", required: true, format: "dd/MM/yyyy",
    default: { relative: "M-1:SOM", format: "dd/MM/yyyy" } },
  { name: "branch", label: "Chi nhánh", type: "enum", required: true, values: ["HN", "DN", "HCM"] },
  { name: "limit", label: "Số dòng tối đa", type: "integer", required: false, min: 1, max: 100 },
  { name: "include_void", label: "Gồm hoá đơn huỷ", type: "boolean", required: false, default: false },
  { name: "at", label: "Thời điểm", type: "datetime", required: false },
];

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.runWorkflow).mockResolvedValue({ run_id: "run_1" });
});

describe("form chạy có kiểu (R-5)", () => {
  it("dựng ô theo KIỂU: date/datetime picker, select enum, ô số, công tắc", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(TYPED));
    renderRun();
    expect((await screen.findByLabelText("Từ ngày") as HTMLInputElement).type).toBe("date");
    expect((screen.getByLabelText("Thời điểm") as HTMLInputElement).type).toBe("datetime-local");
    expect(screen.getByLabelText("Chi nhánh").tagName).toBe("SELECT");
    expect((screen.getByLabelText("Số dòng tối đa") as HTMLInputElement).type).toBe("number");
    expect(screen.getByRole("switch", { name: "Gồm hoá đơn huỷ" }).getAttribute("aria-checked")).toBe("false");
    expect(screen.getByText(/Để trống = Đầu tháng trước \(tính lúc chạy\)/)).toBeTruthy();
  });

  it("KHÔNG đoán ngày theo tên: ô tên date_from nhưng kiểu string là ô chữ", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow([
      { name: "date_from", label: "Mốc", type: "string", required: true },
      { name: "to_date", label: "Đến", required: true },
    ]));
    renderRun();
    expect((await screen.findByLabelText("Mốc") as HTMLInputElement).type).toBe("text");
    expect((screen.getByLabelText("Đến") as HTMLInputElement).type).toBe("text");
  });

  it("nhập sai ⇒ lỗi ngay ở ô, không gửi; sửa đúng ⇒ gửi giá trị ĐÃ đổi kiểu, bỏ ô trống tương đối", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(TYPED));
    renderRun();
    fireEvent.change(await screen.findByLabelText("Số dòng tối đa"), { target: { value: "500" } });
    fireEvent.click(screen.getByRole("button", { name: "Chạy" }));
    expect(await screen.findByText("Lớn nhất là 100.")).toBeTruthy();
    expect(screen.getByText("Bắt buộc nhập.")).toBeTruthy(); // enum bắt buộc chưa chọn
    expect(api.runWorkflow).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Số dòng tối đa"), { target: { value: "25" } });
    fireEvent.change(screen.getByLabelText("Chi nhánh"), { target: { value: "DN" } });
    fireEvent.click(screen.getByRole("switch", { name: "Gồm hoá đơn huỷ" }));
    fireEvent.click(screen.getByRole("button", { name: "Chạy" }));
    expect(await screen.findByText("Run started")).toBeTruthy();
    expect(api.runWorkflow).toHaveBeenCalledWith("wf_1", { branch: "DN", limit: 25, include_void: true });
  });

  it("ô kiểu array/object gửi đúng kiểu: danh sách cách nhau dấu phẩy, đối tượng JSON (E2E-4)", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow([
      { name: "sku", label: "SKU", type: "array", required: true },
      { name: "ticket", label: "Ticket", type: "object", required: true },
    ]));
    renderRun();
    fireEvent.change(await screen.findByLabelText("SKU"), { target: { value: "SKU-1, SKU-2,SKU-3" } });
    fireEvent.change(screen.getByLabelText("Ticket"), { target: { value: "không phải json" } });
    fireEvent.click(screen.getByRole("button", { name: "Chạy" }));
    expect(await screen.findByText(/Cần là một đối tượng JSON/)).toBeTruthy();
    expect(api.runWorkflow).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Ticket"), { target: { value: '{"id": "SSC-MOCK-0101"}' } });
    fireEvent.click(screen.getByRole("button", { name: "Chạy" }));
    expect(await screen.findByText("Run started")).toBeTruthy();
    expect(api.runWorkflow).toHaveBeenCalledWith("wf_1", {
      sku: ["SKU-1", "SKU-2", "SKU-3"], ticket: { id: "SSC-MOCK-0101" } });
  });

  it("server trả 422 param_invalid{key, reason} ⇒ lỗi hiện đúng ô", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(TYPED));
    vi.mocked(api.runWorkflow).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: [{ loc: ["body", "inputs", "date_from"], msg: "parameter 'date_from': bad", type: "param_invalid", key: "date_from", reason: "format" }],
    })));
    renderRun();
    fireEvent.change(await screen.findByLabelText("Chi nhánh"), { target: { value: "HN" } });
    fireEvent.change(screen.getByLabelText("Từ ngày"), { target: { value: "2026-10-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Chạy" }));
    const field = screen.getByLabelText("Từ ngày");
    await waitFor(() => expect(field.getAttribute("aria-invalid")).toBe("true"));
    expect(screen.getByText("Sai định dạng.")).toBeTruthy();
    expect(screen.queryByText(/Không khởi chạy được/)).toBeNull();
  });
});
