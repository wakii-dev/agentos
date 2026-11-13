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

/**
 * TD-0582: "Chạy" chỉ bật khi upload xong VÀ `uploading` đã về null (hai lần setState
 * khác nhau). Bấm ngay khi thấy "Đã tải lên…" là đua với lần render bật nút — một click
 * vào nút còn `disabled` bị bỏ qua và case đỏ khi cả suite chạy chậm. Chờ nút bật rồi
 * mới bấm, thay vì nâng timeout.
 */
async function clickRunWhenEnabled(): Promise<void> {
  const button = screen.getByRole("button", { name: "Chạy" }) as HTMLButtonElement;
  await waitFor(() => expect(button.disabled).toBe(false));
  fireEvent.click(button);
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
    await clickRunWhenEnabled();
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
    await clickRunWhenEnabled();
    expect(await screen.findByText("Run started")).toBeTruthy();
    expect(api.runWorkflow).toHaveBeenCalledWith("wf_1", { tables: ["k/a.csv", "k/b.csv"] });
  });

  it("TD-0414: upload lỗi ⇒ chữ của bộ định dạng chung, không phải thông điệp lỗi thô", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow([
      { name: "report_file", label: "Báo cáo", type: "file", required: true },
    ]));
    vi.mocked(api.uploadRunFile).mockRejectedValue(new ApiError(413, "Payload Too Large", ""));
    renderRun();

    fireEvent.change(await screen.findByLabelText("Báo cáo") as HTMLInputElement,
      { target: { files: [new File(["data"], "report.xlsx")] } });
    expect(await screen.findByText("Không tải được tệp. Vui lòng thử lại.")).toBeTruthy();
    expect(screen.queryByText(/413|Payload Too Large/)).toBeNull();
  });

  it("upload trả về không có khoá kho ⇒ nói rõ tệp chưa được lưu", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow([
      { name: "report_file", label: "Báo cáo", type: "file", required: true },
    ]));
    vi.mocked(api.uploadRunFile).mockResolvedValue({ key: "", filename: "report.xlsx" });
    renderRun();

    fireEvent.change(await screen.findByLabelText("Báo cáo") as HTMLInputElement,
      { target: { files: [new File(["data"], "report.xlsx")] } });
    expect(await screen.findByText("Tệp chưa được lưu vào kho dùng cho ca làm.")).toBeTruthy();
  });
});
