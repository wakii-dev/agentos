/**
 * Form chạy với ô tệp "mẫu cố định" (spec `hr-12-bhxh-decrease-resigned` R-11, T-16):
 * có mẫu đã lưu ⇒ không bắt chọn tệp, hiện phiên bản đang dùng, vẫn cho tải tệp khác cho
 * riêng lượt chạy; chưa có mẫu (hoặc không tải được) ⇒ ô bắt buộc vẫn đòi tệp như cũ.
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

const STORED: WorkflowInput = { name: "bhxh_template", label: "File mẫu D02", type: "file", required: true, stored: true };

function workflow(inputs: WorkflowInput[]): WorkflowDetail {
  return { id: "wf_1", name: "Quy trình", description: "", domain: "", status: "active",
    scheduled: false, schedule: null, steps: [], inputs, required_sessions: [], pending_recordings: [], updated_at: null };
}

function view(latest: boolean): StoredTemplatesView {
  const version = { template_id: "wst_1", input_name: "bhxh_template", version: 3, filename: "d02.xlsx", size_bytes: 10,
    uploaded_by: "hr.owner", uploaded_at: "2026-10-31T03:00:00Z", content_sha256: "x", header_sheets: ["Giảm BHXH"] };
  return { workflow_id: "wf_1", inputs: [{ input_name: "bhxh_template", label: "File mẫu D02", required: true,
    latest: latest ? version : null, versions: latest ? [version] : [] }] };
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
  vi.mocked(api.getWorkflow).mockResolvedValue(workflow([STORED]));
  vi.mocked(api.runWorkflow).mockResolvedValue({ run_id: "run_1" });
});

describe("stored template on the run form", () => {
  it("runs without a file when a stored version exists and shows that version", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view(true));
    renderRun();
    expect(await screen.findByText(/Đang dùng mẫu đã lưu \(phiên bản 3, ngày/)).toBeTruthy();
    expect((screen.getByLabelText("File mẫu D02") as HTMLInputElement).required).toBe(false);
    await waitFor(() => expect(runButton().disabled).toBe(false));
    fireEvent.click(runButton());
    expect(await screen.findByText("Run started")).toBeTruthy();
    expect(api.runWorkflow).toHaveBeenCalledWith("wf_1", {});
  });

  it("sends a file uploaded for this run only", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view(true));
    vi.mocked(api.uploadRunFile).mockResolvedValue({ key: "tenants/t/uploads/u/other.xlsx", filename: "other.xlsx" });
    renderRun();
    const field = await screen.findByLabelText("File mẫu D02");
    await screen.findByText(/Đang dùng mẫu đã lưu/);
    fireEvent.change(field, { target: { files: [new File(["x"], "other.xlsx")] } });
    expect(await screen.findByText("Lượt này dùng tệp vừa tải lên thay cho mẫu đã lưu.")).toBeTruthy();
    await waitFor(() => expect(runButton().disabled).toBe(false));
    fireEvent.click(runButton());
    expect(await screen.findByText("Run started")).toBeTruthy();
    expect(api.runWorkflow).toHaveBeenCalledWith("wf_1", { bhxh_template: "tenants/t/uploads/u/other.xlsx" });
  });

  it("still requires the file when nothing is stored", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view(false));
    renderRun();
    const field = await screen.findByLabelText("File mẫu D02") as HTMLInputElement;
    await waitFor(() => expect(workflowTemplatesApi.list).toHaveBeenCalled());
    expect(field.required).toBe(true);
    expect(runButton().disabled).toBe(true);
    expect(screen.queryByText(/Đang dùng mẫu đã lưu/)).toBeNull();
  });

  it("fails closed when the stored templates cannot be loaded", async () => {
    vi.mocked(workflowTemplatesApi.list).mockRejectedValue(new Error("boom"));
    renderRun();
    await screen.findByLabelText("File mẫu D02");
    await waitFor(() => expect(workflowTemplatesApi.list).toHaveBeenCalled());
    expect(runButton().disabled).toBe(true);
  });

  it("does not ask for stored templates when no input is stored", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow([{ name: "f", label: "Tệp", type: "file", required: true }]));
    renderRun();
    await screen.findByLabelText("Tệp");
    expect(workflowTemplatesApi.list).not.toHaveBeenCalled();
  });
});
