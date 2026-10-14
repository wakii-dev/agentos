import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { WorkflowRunPage } from "@/pages/WorkflowRun";
import { api } from "@/lib/api";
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

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.runWorkflow).mockResolvedValue({ run_id: "run_1" });
});

describe("workflow run inputs", () => {
  it("uploads file inputs and sends object keys while preserving text fields", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow([
      { name: "report_file", label: "Báo cáo", type: "file", required: true },
      { name: "note", label: "Ghi chú", type: "text", required: true },
    ]));
    vi.mocked(api.uploadRunFile).mockResolvedValue({ key: "tenants/t/uploads/u/report.xlsx", filename: "report.xlsx" });
    renderRun();

    const fileField = await screen.findByLabelText("Báo cáo") as HTMLInputElement;
    expect(fileField.type).toBe("file");
    expect((screen.getByLabelText("Ghi chú") as HTMLInputElement).type).toBe("text");
    fireEvent.change(fileField, { target: { files: [new File(["data"], "report.xlsx")] } });
    expect(await screen.findByText("Đã tải lên 1 tệp.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Ghi chú"), { target: { value: "đối chiếu" } });
    fireEvent.click(screen.getByRole("button", { name: "Chạy" }));
    expect(await screen.findByText("Run started")).toBeTruthy();
    expect(api.runWorkflow).toHaveBeenCalledWith("wf_1", {
      report_file: "tenants/t/uploads/u/report.xlsx", note: "đối chiếu",
    });
  });

  it("keeps file arrays as arrays and a source:upload table as a file field", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow([
      { name: "tables", type: "file[]", required: true },
      { name: "legacy", type: "table", source: "upload", required: false },
    ]));
    vi.mocked(api.uploadRunFile)
      .mockResolvedValueOnce({ key: "k/a.csv", filename: "a.csv" })
      .mockResolvedValueOnce({ key: "k/b.csv", filename: "b.csv" });
    renderRun();

    const files = await screen.findByLabelText("tables") as HTMLInputElement;
    expect(files.multiple).toBe(true);
    expect((screen.getByLabelText("legacy") as HTMLInputElement).type).toBe("file");
    fireEvent.change(files, { target: { files: [new File(["a"], "a.csv"), new File(["b"], "b.csv")] } });
    expect(await screen.findByText("Đã tải lên 2 tệp.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Chạy" }));
    expect(await screen.findByText("Run started")).toBeTruthy();
    expect(api.runWorkflow).toHaveBeenCalledWith("wf_1", { tables: ["k/a.csv", "k/b.csv"] });
  });
});
