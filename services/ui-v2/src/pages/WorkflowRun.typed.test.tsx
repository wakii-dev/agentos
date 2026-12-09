import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { WorkflowRunPage } from "@/pages/WorkflowRun";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/http";
import type { WorkflowDetail, WorkflowInput } from "@/lib/types";

vi.mock("@/lib/api", () => ({
  api: { getWorkflow: vi.fn(), uploadRunFile: vi.fn(), runWorkflow: vi.fn(), workflowInputOptions: vi.fn() },
}));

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
  return client;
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
  it("dựng ô theo KIỂU: date = DatePicker (dd/MM/yyyy + nút Mở lịch), datetime native, select enum, ô số, công tắc", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(TYPED));
    renderRun();
    expect((await screen.findByLabelText("Từ ngày") as HTMLInputElement).placeholder).toBe("dd/mm/yyyy");
    expect(screen.getByRole("button", { name: "Mở lịch" })).toBeTruthy();
    expect(api.workflowInputOptions).not.toHaveBeenCalled(); // không ô nào có nguồn ⇒ không gọi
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
    fireEvent.change(screen.getByLabelText("Từ ngày"), { target: { value: "01/10/2026" } });
    fireEvent.click(screen.getByRole("button", { name: "Chạy" }));
    await waitFor(() => expect(api.runWorkflow).toHaveBeenCalledWith("wf_1", { branch: "HN", date_from: "2026-10-01", include_void: false }));
    const field = screen.getByLabelText("Từ ngày");
    await waitFor(() => expect(field.getAttribute("aria-invalid")).toBe("true"));
    expect(screen.getByText("Sai định dạng.")).toBeTruthy();
    expect(screen.queryByText(/Không khởi chạy được/)).toBeNull();
  });
});

/** Ô có nguồn lựa chọn ngoài (spec run-form-options-datepicker R-1…R-3). */
const SOURCED: WorkflowInput[] = [
  { name: "leave_type", label: "Loại phép", type: "string", required: true,
    "x-agentos-options-from": { server: "lc-leave", tool: "getLeaveTypes" } },
  { name: "note", label: "Ghi chú", type: "text", required: false },
];

describe("ô có nguồn lựa chọn (R-1…R-3)", () => {
  it("nạp danh sách qua api.workflowInputOptions ⇒ dropdown nhãn · hint; gửi run với value của lựa chọn", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockResolvedValue({ options: { leave_type: {
      choices: [{ value: "ODY", label: "Phép năm", hint: "tối đa 12 ngày" }, { value: "SIC", label: "Nghỉ ốm", hint: null }],
      error: null } } });
    renderRun();
    const select = await screen.findByLabelText("Loại phép") as HTMLSelectElement;
    expect(select.tagName).toBe("SELECT");
    await waitFor(() => expect(select.disabled).toBe(false));
    expect(api.workflowInputOptions).toHaveBeenCalledWith("wf_1");
    expect(screen.getByRole("option", { name: "Phép năm · tối đa 12 ngày" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "Nghỉ ốm" })).toBeTruthy();
    const run = screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement;
    expect(run.disabled).toBe(false);
    fireEvent.change(select, { target: { value: "ODY" } });
    fireEvent.click(run);
    expect(await screen.findByText("Run started")).toBeTruthy();
    expect(api.runWorkflow).toHaveBeenCalledWith("wf_1", { leave_type: "ODY" });
  });

  it("đang nạp ⇒ select khoá 'Đang lấy danh sách…' và Chạy khoá (fail-closed)", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockReturnValue(new Promise(() => {}));
    renderRun();
    const select = await screen.findByLabelText("Loại phép") as HTMLSelectElement;
    await waitFor(() => expect(select.disabled).toBe(true));
    expect(screen.getByRole("option", { name: "Đang lấy danh sách…" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("đã có danh sách rồi refetch nền (promise treo) ⇒ select + Chạy KHÔNG khoá, không nháy 'Chưa có danh sách' (TD-2283)", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockResolvedValueOnce({ options: { leave_type: {
      choices: [{ value: "ODY", label: "Phép năm", hint: null }], error: null } } });
    const client = renderRun();
    const select = await screen.findByLabelText("Loại phép") as HTMLSelectElement;
    await screen.findByRole("option", { name: "Phép năm" });
    await waitFor(() => expect(select.disabled).toBe(false));

    vi.mocked(api.workflowInputOptions).mockReturnValue(new Promise(() => {}));
    void client.invalidateQueries({ queryKey: ["workflow-input-options", "wf_1"] });
    await waitFor(() => expect(client.isFetching({ queryKey: ["workflow-input-options", "wf_1"] })).toBe(1));

    expect(select.disabled).toBe(false);
    expect((screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByRole("option", { name: "Đang lấy danh sách…" })).toBeNull();
    expect(screen.queryByRole("option", { name: "— Chưa có danh sách để chọn —" })).toBeNull();
    expect(screen.getByRole("option", { name: "Phép năm" })).toBeTruthy();
  });

  it("lần nạp đầu (chưa có data) vẫn khoá + hiện 'Đang lấy danh sách…', chưa giải thích lý do khoá (TD-2283)", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockReturnValue(new Promise(() => {}));
    renderRun();
    const select = await screen.findByLabelText("Loại phép") as HTMLSelectElement;
    await waitFor(() => expect(select.disabled).toBe(true));
    expect(screen.getByRole("option", { name: "Đang lấy danh sách…" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByText(/Chưa chạy được: có ô bắt buộc/)).toBeNull();
  });

  it("ô lỗi từ server ⇒ câu lỗi + Thử lại nạp lại; Chạy khoá tới khi có danh sách; KHÔNG rơi về ô chữ", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions)
      .mockResolvedValueOnce({ options: { leave_type: { choices: [], error: "Em chưa lấy được danh sách «Loại phép»." } } })
      .mockResolvedValueOnce({ options: { leave_type: { choices: [{ value: "ODY", label: "Phép năm", hint: null }], error: null } } });
    renderRun();
    expect(await screen.findByText("Em chưa lấy được danh sách «Loại phép».")).toBeTruthy();
    const select = screen.getByLabelText("Loại phép") as HTMLSelectElement;
    expect(select.tagName).toBe("SELECT");
    expect(select.disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement).disabled).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: /Thử lại lấy danh sách Loại phép/ }));
    expect(await screen.findByRole("option", { name: "Phép năm" })).toBeTruthy();
    expect(api.workflowInputOptions).toHaveBeenCalledTimes(2);
    await waitFor(() => expect((screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement).disabled).toBe(false));
  });

  it("ô có nguồn lỗi ⇒ ô chọn nói rõ không có danh sách (không phải '— Chọn —') và Chạy giải thích vì sao khoá (#1711)", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockResolvedValue({ options: { leave_type: { choices: [], error: "Hệ thống nghỉ phép chỉ nhận yêu cầu từ tài khoản công ty." } } });
    renderRun();
    const select = await screen.findByLabelText("Loại phép") as HTMLSelectElement;
    await screen.findByText(/chỉ nhận yêu cầu từ tài khoản công ty/);
    expect(screen.getByRole("option", { name: "— Chưa có danh sách để chọn —" })).toBeTruthy();
    expect(screen.queryByRole("option", { name: "— Chọn —" })).toBeNull();
    const run = screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement;
    expect(run.disabled).toBe(true);
    const why = screen.getByText(/Chưa chạy được: có ô bắt buộc chưa lấy được danh sách/);
    expect(run.getAttribute("aria-describedby")).toBe(why.id);
    // Đang nạp thì chưa giải thích (tránh nháy chữ).
    expect(select.disabled).toBe(true);
  });

  // #1711 (verify-H): câu server chèn mã máy chủ (`lc-leave`) và nút Thử lại vẫn hiện dù thử lại vô ích.
  it.each(["source_invalid", "table_unavailable"])(
    "lý do %s ⇒ câu của form nêu tên ô, không lộ lỗi kỹ thuật, không có Thử lại",
    async (reason) => {
      vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
      vi.mocked(api.workflowInputOptions).mockResolvedValue({ options: { leave_type: {
        choices: [], reason,
        error: "Em chưa lấy được danh sách «Loại phép» từ hệ thống (Máy chủ công cụ 'lc-leave' đang tắt.), anh chị thử lại sau giúp em.",
      } } });
      renderRun();
      expect(await screen.findByText(/Chưa lấy được danh sách «Loại phép»: hệ thống cung cấp danh sách này chưa sẵn sàng/)).toBeTruthy();
      expect(document.body.textContent).not.toContain("lc-leave");
      expect(screen.queryByRole("button", { name: /Thử lại/ })).toBeNull();
      expect((screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement).disabled).toBe(true);
    },
  );

  it("lý do sso_required ⇒ giữ câu của server (đã nêu tên hệ thống), không Thử lại (#1711)", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockResolvedValue({ options: { leave_type: {
      choices: [], reason: "sso_required", error: "Inside - Nghỉ phép chỉ nhận yêu cầu từ tài khoản công ty.",
    } } });
    renderRun();
    expect(await screen.findByText("Inside - Nghỉ phép chỉ nhận yêu cầu từ tài khoản công ty.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Thử lại/ })).toBeNull();
  });

  it("lý do sso_relogin ⇒ giữ câu của server (cách đăng nhập lại), không Thử lại (#1877)", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockResolvedValue({ options: { leave_type: {
      choices: [], reason: "sso_relogin", error: "Inside - Nghỉ phép chưa nhận được phiên đăng nhập công ty.",
    } } });
    renderRun();
    expect(await screen.findByText("Inside - Nghỉ phép chưa nhận được phiên đăng nhập công ty.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Thử lại/ })).toBeNull();
  });

  it("lý do tạm thời (timeout) ⇒ câu của form + vẫn có Thử lại (#1711)", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockResolvedValue({ options: { leave_type: {
      choices: [], reason: "timeout", error: "lc-leave quá thời gian chờ",
    } } });
    renderRun();
    expect(await screen.findByText(/hệ thống phản hồi chậm hoặc đang lỗi tạm thời/)).toBeTruthy();
    expect(document.body.textContent).not.toContain("lc-leave");
    expect(screen.getByRole("button", { name: /Thử lại lấy danh sách Loại phép/ })).toBeTruthy();
  });

  it("đang nạp danh sách ⇒ Chạy khoá nhưng KHÔNG có aria-describedby trỏ tới dòng lý do chưa render (#1711)", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockReturnValue(new Promise(() => {}));
    renderRun();
    await screen.findByLabelText("Loại phép");
    const run = screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement;
    expect(run.disabled).toBe(true);
    expect(screen.queryByText(/Chưa chạy được/)).toBeNull();
    expect(run.hasAttribute("aria-describedby")).toBe(false);
  });

  it("danh sách sẵn sàng ⇒ không có dòng giải thích khoá Chạy (#1711)", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockResolvedValue({ options: { leave_type: { choices: [{ value: "ODY", label: "Phép năm", hint: null }], error: null } } });
    renderRun();
    await screen.findByRole("option", { name: "Phép năm" });
    expect(screen.queryByText(/Chưa chạy được/)).toBeNull();
  });

  it("request lỗi (vd 403) ⇒ câu lỗi chung ở ô + Chạy khoá", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockRejectedValue(new ApiError(502, "Bad Gateway", ""));
    renderRun();
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByText(/502|Bad Gateway/)).toBeNull();
  });

  it("server quên trả ô có nguồn ⇒ báo lỗi ở ô, không coi là danh sách rỗng hợp lệ", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(SOURCED));
    vi.mocked(api.workflowInputOptions).mockResolvedValue({ options: {} });
    renderRun();
    expect(await screen.findByText("Máy chủ không trả danh sách cho ô này.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
