/**
 * Lưu mẫu cố định trên trang cấu hình quy trình (spec `hr-12-bhxh-decrease-resigned` R-11, T-16).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StoredTemplateManager } from "@/components/workflows/StoredTemplateManager";
import { ApiError, call } from "@/lib/http";
import * as load from "@/lib/artifactPreview/load";
import type { PreviewSource } from "@/lib/artifactPreview/source";
import { workflowTemplatesApi, type StoredTemplateVersion, type StoredTemplatesView } from "@/lib/workflowTemplatesApi";
import type { WorkflowInput } from "@/lib/types";

vi.mock("@/lib/workflowTemplatesApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workflowTemplatesApi")>();
  return { ...actual, workflowTemplatesApi: { list: vi.fn(), upload: vi.fn() } };
});
// `storedTemplateSource` xin link qua client THẬT → chặn ở `call` (một lớp HTTP).
vi.mock("@/lib/http", async (orig) => ({ ...(await orig<typeof import("@/lib/http")>()), call: vi.fn() }));
vi.mock("@/lib/artifactPreview/load", () => ({ loadPreview: vi.fn() }));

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
    expect(workflowTemplatesApi.upload).toHaveBeenCalledWith("wf_1", "mau", file, "stored");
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

  it("bản hiện hành và từng bản cũ có nút xem trước / tải về; xem trước mở hộp thoại của đúng phiên bản (R-10)", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view([version(2), version(1)]));
    vi.mocked(call).mockResolvedValue({ url: "https://files.test/v1?sig=1" });
    vi.mocked(load.loadPreview).mockImplementation(async (source: PreviewSource) => {
      await source.getUrl();
      return { kind: "sheets", hiddenSheets: 0, sheets: [{ name: "Sheet1", rows: [["A"]], hiddenRows: 0, hiddenCols: 0 }] };
    });
    const user = userEvent.setup();
    renderManager(false);
    await screen.findByText(/Mẫu đã lưu: phiên bản 2/);
    // Bản hiện hành (v2) ở đầu + trong lịch sử; bản cũ v1 trong lịch sử.
    expect(screen.getAllByRole("button", { name: "Xem trước mau-v2.xlsx" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Tải về mau-v2.xlsx" })).toHaveLength(2);
    const old = screen.getByTestId("stored-template-actions-mau-v1");
    expect(within(old).getByRole("button", { name: "Tải về mau-v1.xlsx" })).toBeTruthy();
    await user.click(within(old).getByRole("button", { name: "Xem trước mau-v1.xlsx" }));
    await screen.findByRole("dialog", { name: "Xem trước: mau-v1.xlsx" });
    await screen.findByRole("table");
    expect(call).toHaveBeenCalledWith("/workflows/wf_1/stored-templates/mau/versions/1/download-url");
  });
});

describe("StoredTemplateManager — file mẫu (spec run-input-sample-file R-2)", () => {
  const SAMPLE_INPUT: WorkflowInput = { name: "mau", label: "Danh sách ký", type: "file", required: true, sample: true,
    accept: ".xlsx,.docx" };

  function renderSample() {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}>
      <StoredTemplateManager workflowId="wf_1" input={SAMPLE_INPUT} canEdit role="sample" />
    </QueryClientProvider>);
  }

  it("dùng chữ của file mẫu, xin danh sách + lưu với role sample", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValueOnce(view([])).mockResolvedValue(view([version(1)]));
    vi.mocked(workflowTemplatesApi.upload).mockResolvedValue(version(1));
    renderSample();
    expect(await screen.findByText("File mẫu cho người chạy tải về")).toBeTruthy();
    expect(screen.getByText("Người chạy bấm 'Tải file mẫu' để lấy file này; lượt chạy KHÔNG dùng file này làm dữ liệu."))
      .toBeTruthy();
    expect(workflowTemplatesApi.list).toHaveBeenCalledWith("wf_1", "sample");
    const picker = screen.getByLabelText("Tải file mẫu lên") as HTMLInputElement;
    expect(picker.accept).toBe(".xlsx,.docx");
    const file = new File(["x"], "mau.xlsx");
    fireEvent.change(picker, { target: { files: [file] } });
    expect(await screen.findByText("Đã lưu phiên bản 1.")).toBeTruthy();
    expect(workflowTemplatesApi.upload).toHaveBeenCalledWith("wf_1", "mau", file, "sample");
    expect(await screen.findByLabelText("Thay file mẫu (tạo phiên bản mới, bản cũ vẫn giữ)")).toBeTruthy();
  });

  it("xem/tải một phiên bản file mẫu đi qua route sample", async () => {
    vi.mocked(workflowTemplatesApi.list).mockResolvedValue(view([version(1)]));
    vi.mocked(call).mockResolvedValue({ url: "https://files.test/s" });
    const tab = { location: { href: "" }, opener: {}, close: vi.fn() } as unknown as Window;
    const open = vi.spyOn(window, "open").mockReturnValue(tab);
    const user = userEvent.setup();
    renderSample();
    await screen.findByText(/File mẫu: phiên bản 1/);
    await user.click(screen.getAllByRole("button", { name: "Tải về mau-v1.xlsx" })[0]);
    await waitFor(() => expect(tab.location.href).toBe("https://files.test/s"));
    expect(call).toHaveBeenCalledWith("/workflows/wf_1/stored-templates/mau/versions/1/download-url?role=sample");
    open.mockRestore();
  });
});
