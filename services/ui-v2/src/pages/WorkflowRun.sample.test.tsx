/**
 * Form chạy với ô tệp có file mẫu (spec `run-input-sample-file` R-3 · R-4 · R-6): có file mẫu ⇒
 * nút "Tải file mẫu" + tên tệp; file mẫu KHÔNG bao giờ thay tệp của lượt chạy — ô bắt buộc vẫn đòi
 * tệp, nút Chạy khoá tới khi chọn tệp. Danh sách file mẫu xin ở `?role=sample`, chỉ khi có ô sample.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { WorkflowRunPage } from "@/pages/WorkflowRun";
import { api } from "@/lib/api";
import { workflowTemplatesApi, type StoredTemplatesView } from "@/lib/workflowTemplatesApi";
import type { WorkflowDetail, WorkflowInput } from "@/lib/types";

vi.mock("@/lib/api", () => ({ api: { getWorkflow: vi.fn(), uploadRunFile: vi.fn(), runWorkflow: vi.fn() } }));
vi.mock("@/lib/workflowTemplatesApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workflowTemplatesApi")>();
  return { ...actual, workflowTemplatesApi: { list: vi.fn(), upload: vi.fn() } };
});

const SAMPLE: WorkflowInput = {
  name: "contract_list", label: "Danh sách ký", type: "file", required: true, sample: true, note: "Điền theo file mẫu.",
};

function workflow(inputs: WorkflowInput[]): WorkflowDetail {
  return { id: "wf_1", name: "Quy trình", description: "", domain: "", status: "active",
    scheduled: false, schedule: null, steps: [], inputs, required_sessions: [], pending_recordings: [], updated_at: null };
}

function view(latest: boolean): StoredTemplatesView {
  const version = { template_id: "wst_1", workflow_id: "wf_1", role: "sample" as const, input_name: "contract_list",
    version: 1, filename: "hr07a-mau-danh-sach-ky.xlsx", size_bytes: 10, uploaded_by: "hr.owner",
    uploaded_at: "2026-11-13T03:00:00Z", content_sha256: "x", header_sheets: [] };
  return { workflow_id: "wf_1", role: "sample", inputs: [{ input_name: "contract_list", label: "Danh sách ký",
    required: true, latest: latest ? version : null, versions: latest ? [version] : [] }] };
}

function renderRun() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter([
    { path: "/workflows/:id/run", element: <WorkflowRunPage /> },
    { path: "/runs/:id", element: <div>Run started</div> },
  ], { initialEntries: ["/workflows/wf_1/run"] });
  render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>);
}

const runButton = () => screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement;

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.getWorkflow).mockResolvedValue(workflow([SAMPLE]));
  vi.mocked(api.runWorkflow).mockResolvedValue({ run_id: "run_1" });
});

describe("sample file on the run form", () => {
  it("shows the download button + note but still requires the run's own file (R-3)", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view(true));
    renderRun();
    expect(await screen.findByRole("button", { name: "Tải file mẫu hr07a-mau-danh-sach-ky.xlsx" })).toBeTruthy();
    expect(workflowTemplatesApi.list).toHaveBeenCalledWith("wf_1", "sample");
    expect(screen.getByText("Điền theo file mẫu.")).toBeTruthy();
    const field = screen.getByLabelText("Danh sách ký") as HTMLInputElement;
    expect(field.required).toBe(true);
    expect(runButton().disabled).toBe(true);
    expect(api.runWorkflow).not.toHaveBeenCalled();
  });

  it("runs with the uploaded file only — never the sample", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view(true));
    vi.mocked(api.uploadRunFile).mockResolvedValue({ key: "tenants/t/uploads/u/list.xlsx", filename: "list.xlsx" });
    renderRun();
    await screen.findByRole("button", { name: /Tải file mẫu/ });
    fireEvent.change(screen.getByLabelText("Danh sách ký"), { target: { files: [new File(["x"], "list.xlsx")] } });
    await waitFor(() => expect(runButton().disabled).toBe(false));
    fireEvent.click(runButton());
    expect(await screen.findByText("Run started")).toBeTruthy();
    expect(api.runWorkflow).toHaveBeenCalledWith("wf_1", { contract_list: "tenants/t/uploads/u/list.xlsx" });
  });

  it("no saved sample ⇒ no button", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view(false));
    renderRun();
    await screen.findByLabelText("Danh sách ký");
    await waitFor(() => expect(workflowTemplatesApi.list).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: /Tải file mẫu/ })).toBeNull();
  });

  it("does not ask for samples when no input is a sample input", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow([{ name: "f", label: "Tệp", type: "file", required: true }]));
    renderRun();
    await screen.findByLabelText("Tệp");
    expect(workflowTemplatesApi.list).not.toHaveBeenCalled();
  });
});
