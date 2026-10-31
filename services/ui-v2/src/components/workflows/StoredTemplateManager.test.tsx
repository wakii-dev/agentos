/**
 * Lưu mẫu cố định trên trang cấu hình quy trình (spec `hr-12-bhxh-decrease-resigned` R-11, T-16).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StoredTemplateManager } from "@/components/workflows/StoredTemplateManager";
import { ApiError } from "@/lib/http";
import { workflowTemplatesApi, type StoredTemplateVersion, type StoredTemplatesView } from "@/lib/workflowTemplatesApi";
import type { WorkflowInput } from "@/lib/types";

vi.mock("@/lib/workflowTemplatesApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workflowTemplatesApi")>();
  return { ...actual, workflowTemplatesApi: { list: vi.fn(), upload: vi.fn() } };
});

const INPUT: WorkflowInput = { name: "mau", label: "File mẫu", type: "file", required: true, stored: true };

function version(n: number): StoredTemplateVersion {
  return { template_id: `wst_${n}`, input_name: "mau", version: n, filename: `mau-v${n}.xlsx`, size_bytes: 10,
    uploaded_by: "hr.owner", uploaded_at: "2026-10-31T03:00:00Z", content_sha256: "x", header_sheets: ["Sheet1"] };
}

function view(versions: StoredTemplateVersion[]): StoredTemplatesView {
  return { workflow_id: "wf_1", inputs: [{ input_name: "mau", label: "File mẫu", required: true,
    latest: versions[0] ?? null, versions }] };
}

function renderManager(canEdit = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><StoredTemplateManager workflowId="wf_1" input={INPUT} canEdit={canEdit} /></QueryClientProvider>);
}

beforeEach(() => vi.clearAllMocks());

describe("StoredTemplateManager", () => {
  it("gives one hint that fits any stored file — no template-only marker example", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view([]));
    renderManager();
    expect(await screen.findByText("Tệp Excel .xlsx. Mọi lượt chạy không chọn tệp sẽ dùng phiên bản mới nhất.")).toBeTruthy();
    expect(screen.queryByText(/\{\{ma_nv\}\}/)).toBeNull();
  });

  it("shows that nothing is stored yet and uploads the first version", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValueOnce(view([])).mockResolvedValue(view([version(1)]));
    vi.mocked(workflowTemplatesApi.upload).mockResolvedValue(version(1));
    renderManager();
    expect(await screen.findByText(/Chưa lưu mẫu/)).toBeTruthy();
    const file = new File(["x"], "mau.xlsx");
    fireEvent.change(screen.getByLabelText("Tải mẫu lên"), { target: { files: [file] } });
    expect(await screen.findByText("Đã lưu phiên bản 1.")).toBeTruthy();
    expect(workflowTemplatesApi.upload).toHaveBeenCalledWith("wf_1", "mau", file);
    expect(await screen.findByText(/Mẫu đã lưu: phiên bản 1 · mau-v1.xlsx/)).toBeTruthy();
  });

  it("offers replacing (new version) and lists the history", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view([version(2), version(1)]));
    renderManager();
    expect(await screen.findByText(/Mẫu đã lưu: phiên bản 2/)).toBeTruthy();
    expect(screen.getByLabelText("Thay mẫu (tạo phiên bản mới, bản cũ vẫn giữ)")).toBeTruthy();
    expect(screen.getByText("Các phiên bản đã lưu (2)")).toBeTruthy();
  });

  it("shows the server's reason when a file is refused", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view([]));
    vi.mocked(workflowTemplatesApi.upload).mockRejectedValue(
      new ApiError(422, "Unprocessable", JSON.stringify({ detail: "Chưa lưu: chỉ nhận tệp mẫu Excel .xlsx." })));
    renderManager();
    await screen.findByText(/Chưa lưu mẫu/);
    fireEvent.change(screen.getByLabelText("Tải mẫu lên"), { target: { files: [new File(["x"], "a.xls")] } });
    expect((await screen.findByRole("alert")).textContent).toMatch(/xlsx/);
  });

  it("is read-only without workflow.edit", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view([version(1)]));
    renderManager(false);
    expect(await screen.findByText(/Mẫu đã lưu: phiên bản 1/)).toBeTruthy();
    expect(screen.queryByLabelText("Thay mẫu (tạo phiên bản mới, bản cũ vẫn giữ)")).toBeNull();
  });
});
