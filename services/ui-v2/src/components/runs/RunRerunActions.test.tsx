/**
 * spec run-rerun R-1, R-3, R-7: "Chạy lại" xác nhận → gửi lại dữ liệu ca cũ qua cửa chạy kèm
 * `rerun_of` → sang ca mới; server báo lỗi theo ô (422) ⇒ sang form sửa `?from=` mang lỗi.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider, useLocation } from "react-router-dom";
import { RunRerunActions } from "@/components/runs/RunRerunActions";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/http";
import type { WorkflowDetail } from "@/lib/types";
import type { RunInputs } from "@/lib/runInputsTypes";

vi.mock("@/lib/api", () => ({ api: { getRunInputs: vi.fn(), getWorkflow: vi.fn(), runWorkflow: vi.fn() } }));

const SOURCE: RunInputs = {
  workflow_id: "wf_1", has_clock: true,
  inputs: { period: "2026-09", branch: "HCM01" },
  files: {
    statement: [{ key: "tenants/t1/uploads/a/sao-ke.xlsx", filename: "sao-ke.xlsx" }],
    extras: [{ key: "tenants/t1/uploads/b/1.csv", filename: "1.csv" }],
  },
  dropped_inputs: ["old_field"],
};

const WORKFLOW = {
  id: "wf_1", name: "Quy trình", inputs: [
    { name: "period", type: "text" }, { name: "branch", type: "text" },
    { name: "statement", type: "file" }, { name: "extras", type: "file[]" },
  ],
} as unknown as WorkflowDetail;

function EditForm() {
  const location = useLocation();
  return <pre data-testid="edit">{`${location.pathname}${location.search}|${JSON.stringify(location.state)}`}</pre>;
}

function renderActions() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter([
    { path: "/runs/:id", element: <div><RunRerunActions runId="run_old" workflowId="wf_1" /></div> },
    { path: "/workflows/:id/run", element: <EditForm /> },
  ], { initialEntries: ["/runs/run_old"] });
  render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>);
  return router;
}

async function confirm(): Promise<void> {
  fireEvent.click(screen.getByRole("button", { name: "Chạy lại" }));
  const dialog = await screen.findByRole("dialog");
  await within(dialog).findByText(/bản mới nhất của quy trình/);
  const button = within(dialog).getByRole("button", { name: "Chạy lại" }) as HTMLButtonElement;
  await waitFor(() => expect(button.disabled).toBe(false));
  fireEvent.click(button);
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.getRunInputs).mockResolvedValue(SOURCE);
  vi.mocked(api.getWorkflow).mockResolvedValue(WORKFLOW);
});

describe("RunRerunActions", () => {
  it("xác nhận nêu bản mới nhất, mốc thời gian giữ như ca cũ và ô bị bỏ", async () => {
    renderActions();
    fireEvent.click(screen.getByRole("button", { name: "Chạy lại" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText(/dùng lại dữ liệu và tệp của ca này/)).toBeTruthy();
    expect(within(dialog).getByText(/Mốc thời gian giữ như ca này/)).toBeTruthy();
    expect(within(dialog).getByText(/old_field/)).toBeTruthy();
    expect(api.runWorkflow).not.toHaveBeenCalled();
  });

  it("ca cũ không có mốc ⇒ nói mốc tính theo lúc chạy lại", async () => {
    vi.mocked(api.getRunInputs).mockResolvedValue({ ...SOURCE, has_clock: false, dropped_inputs: [] });
    renderActions();
    fireEvent.click(screen.getByRole("button", { name: "Chạy lại" }));
    expect(await screen.findByText(/tính theo lúc chạy lại/)).toBeTruthy();
  });

  it("xác nhận ⇒ POST dữ liệu + khoá tệp (một tệp = chuỗi, nhiều tệp = mảng) kèm rerun_of ⇒ sang ca mới", async () => {
    vi.mocked(api.runWorkflow).mockResolvedValue({ run_id: "run_new" });
    const router = renderActions();
    await confirm();
    await waitFor(() => expect(router.state.location.pathname).toBe("/runs/run_new"));
    expect(api.runWorkflow).toHaveBeenCalledWith("wf_1", {
      period: "2026-09", branch: "HCM01",
      statement: "tenants/t1/uploads/a/sao-ke.xlsx", extras: ["tenants/t1/uploads/b/1.csv"],
    }, { rerunOf: "run_old" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("422 theo ô ⇒ sang form sửa ?from= mang lỗi của server", async () => {
    const detail = [{ loc: ["body", "inputs", "statement"], msg: "x", type: "param_invalid", key: "statement", reason: "file_missing" }];
    vi.mocked(api.runWorkflow).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({ detail })));
    renderActions();
    await confirm();
    const edit = await screen.findByTestId("edit");
    expect(edit.textContent).toContain("/workflows/wf_1/run?from=run_old");
    expect(JSON.parse(edit.textContent!.split("|")[1]!)).toEqual({ rerunErrors: detail });
  });

  it("lỗi khác ⇒ báo trong hộp, không rời trang", async () => {
    vi.mocked(api.runWorkflow).mockRejectedValue(new ApiError(503, "Unavailable", ""));
    const router = renderActions();
    await confirm();
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByRole("alert")).toBeTruthy();
    expect(router.state.location.pathname).toBe("/runs/run_old");
  });

  it("Sửa dữ liệu rồi chạy ⇒ mở form ?from= không gọi API chạy", async () => {
    renderActions();
    fireEvent.click(screen.getByRole("button", { name: "Sửa dữ liệu rồi chạy" }));
    expect((await screen.findByTestId("edit")).textContent).toContain("/workflows/wf_1/run?from=run_old|null");
    expect(api.runWorkflow).not.toHaveBeenCalled();
  });

  it("bản mới có ô bắt buộc mà ca cũ không có ⇒ không gửi, sang form sửa báo đúng ô (R-3)", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue({
      ...WORKFLOW, inputs: [...(WORKFLOW.inputs ?? []), { name: "store_code", type: "text", required: true }],
    } as unknown as WorkflowDetail);
    renderActions();
    await confirm();
    const edit = await screen.findByTestId("edit");
    expect(edit.textContent).toContain("/workflows/wf_1/run?from=run_old");
    const state = JSON.parse(edit.textContent!.split("|")[1]!);
    expect(state.rerunErrors.map((e: { key: string }) => e.key)).toEqual(["store_code"]);
    expect(api.runWorkflow).not.toHaveBeenCalled();
  });
});
