/**
 * Ô tệp của form chạy — mẫu đã lưu có nút xem trước / tải về (spec `hr-bhxh-worker-consolidation`
 * R-10): dùng chung hộp thoại xem trước + đường tải với file kết quả, link xin qua API mẫu đã lưu.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RunFileField } from "@/components/runs/RunFileField";
import * as load from "@/lib/artifactPreview/load";
import type { PreviewSource } from "@/lib/artifactPreview/source";
import type { WorkflowInput } from "@/lib/types";
import { call } from "@/lib/http";
import type { StoredTemplateVersion } from "@/lib/workflowTemplatesApi";
import { spyDownloads } from "@/test/downloadKit";

vi.mock("@/lib/artifactPreview/load", () => ({ loadPreview: vi.fn() }));
vi.mock("@/lib/http", async (orig) => ({ ...(await orig<typeof import("@/lib/http")>()), call: vi.fn() }));
const LINK_PATH = "/workflows/wf_1/stored-templates/bhxh_template/versions/3/download-url";
const loadMock = vi.mocked(load.loadPreview);

const INPUT: WorkflowInput = { name: "bhxh_template", label: "File mẫu D02", type: "file", required: true, stored: true };
const STORED: StoredTemplateVersion = {
  template_id: "wst_1", workflow_id: "wf_1", input_name: "bhxh_template", version: 3, filename: "d02.xlsx",
  size_bytes: 10, uploaded_by: "hr.owner", uploaded_at: "2026-10-31T03:00:00Z", content_sha256: "x",
  header_sheets: ["Giảm BHXH"],
};

function renderField(stored: StoredTemplateVersion | null, input: WorkflowInput = INPUT,
  sample: StoredTemplateVersion | null = null) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RunFileField input={input} stored={stored} sample={sample} uploading={false} disabled={false} onFiles={() => undefined} />
    </QueryClientProvider>,
  );
}

const SAMPLE_INPUT: WorkflowInput = {
  name: "contract_list", label: "Danh sách ký", type: "file", required: true, sample: true,
  note: "Mã mẫu: HD01, HD02, HD03, HD04.",
};
const SAMPLE: StoredTemplateVersion = { ...STORED, template_id: "wst_9", role: "sample", input_name: "contract_list",
  version: 1, filename: "hr07a-mau-danh-sach-ky.xlsx" };

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(call).mockResolvedValue({ url: "https://files.test/d02?sig=1", filename: "d02.xlsx" });
});

describe("RunFileField — mẫu đã lưu (R-10)", () => {
  it("hiện tên tệp + nút xem trước / tải về có nhãn nêu tên tệp", () => {
    renderField(STORED);
    expect(screen.getByText("d02.xlsx")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Xem trước d02.xlsx" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Tải về d02.xlsx" })).toBeTruthy();
  });

  it("bấm xem trước ⇒ mở hộp thoại chung, nội dung lấy qua link của ĐÚNG phiên bản", async () => {
    loadMock.mockImplementation(async (source: PreviewSource) => {
      await source.getUrl();
      return { kind: "sheets", hiddenSheets: 0,
        sheets: [{ name: "Giảm BHXH", rows: [["STT"], ["1"]], hiddenRows: 0, hiddenCols: 0 }] };
    });
    const user = userEvent.setup();
    renderField(STORED);
    await user.click(screen.getByRole("button", { name: "Xem trước d02.xlsx" }));
    const dialog = await screen.findByRole("dialog", { name: "Xem trước: d02.xlsx" });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    await screen.findByRole("table");
    expect(loadMock.mock.calls[0][1]).toBe("xlsx");
    expect(call).toHaveBeenCalledWith(LINK_PATH);
  });

  it("bấm tải về ⇒ tab mới tới link ký sẵn của phiên bản", async () => {
    const dl = spyDownloads();
    const user = userEvent.setup();
    renderField(STORED);
    await user.click(screen.getByRole("button", { name: "Tải về d02.xlsx" }));
    await waitFor(() => expect(dl.hrefs).toEqual(["https://files.test/d02?sig=1"]));
    expect(dl.open).not.toHaveBeenCalled();
    expect(call).toHaveBeenCalledWith(LINK_PATH);
    dl.restore();
  });

  it("không có mẫu đã lưu ⇒ không có nút xem/tải", () => {
    renderField(null);
    expect(screen.queryByRole("button", { name: /Xem trước|Tải về/ })).toBeNull();
  });
});

describe("RunFileField — file mẫu + ghi chú (spec run-input-sample-file R-4 · R-6)", () => {
  it("hiện note của ô, nối với ô chọn tệp bằng aria-describedby", () => {
    renderField(null, SAMPLE_INPUT);
    const note = screen.getByText("Mã mẫu: HD01, HD02, HD03, HD04.");
    const field = screen.getByLabelText("Danh sách ký");
    expect(field.getAttribute("aria-describedby")).toBe(note.id);
  });

  it("ô stored có note ⇒ hiện cả note lẫn gợi ý \"Không cần chọn tệp…\"", () => {
    renderField(STORED, { ...INPUT, note: "Tiêu đề phải giữ nguyên." });
    expect(screen.getByText("Tiêu đề phải giữ nguyên.")).toBeTruthy();
    expect(screen.getByText(/Không cần chọn tệp/)).toBeTruthy();
  });

  it("có file mẫu ⇒ nút \"Tải file mẫu\" kèm tên tệp, tải qua route sample; ô vẫn bắt buộc", async () => {
    const dl = spyDownloads();
    const user = userEvent.setup();
    renderField(null, SAMPLE_INPUT, SAMPLE);
    expect(screen.getByText("hr07a-mau-danh-sach-ky.xlsx")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Tải file mẫu hr07a-mau-danh-sach-ky.xlsx" }));
    await waitFor(() => expect(dl.hrefs).toEqual(["https://files.test/d02?sig=1"]));
    expect(dl.open).not.toHaveBeenCalled();
    expect(call).toHaveBeenCalledWith(
      "/workflows/wf_1/stored-templates/contract_list/versions/1/download-url?role=sample");
    expect((screen.getByLabelText("Danh sách ký") as HTMLInputElement).required).toBe(true);
    dl.restore();
  });

  it("chưa có file mẫu ⇒ không có nút", () => {
    renderField(null, SAMPLE_INPUT, null);
    expect(screen.queryByRole("button", { name: /Tải file mẫu/ })).toBeNull();
  });
});

describe("RunFileField — tệp của ca trước (spec run-rerun R-2, R-7)", () => {
  const PLAIN: WorkflowInput = { name: "statement", label: "Sao kê", type: "file", required: true };
  const renderPlain = (props: Partial<Parameters<typeof RunFileField>[0]>) => render(
    <QueryClientProvider client={new QueryClient()}>
      <RunFileField input={PLAIN} uploading={false} disabled={false} onFiles={() => undefined} {...props} />
    </QueryClientProvider>,
  );

  it("đang dùng lại tệp cũ ⇒ nêu tên tệp, ô không còn bắt buộc chọn", () => {
    renderPlain({ uploaded: "tenants/t/uploads/a/sao-ke.xlsx", reusedNames: ["sao-ke.xlsx"] });
    expect(screen.getByText(/Dùng lại tệp của ca trước/).textContent).toContain("sao-ke.xlsx");
    expect(screen.queryByText(/Đã tải lên/)).toBeNull();
    expect((screen.getByLabelText("Sao kê") as HTMLInputElement).required).toBe(false);
  });

  it("lỗi của ô hiện ngay dưới ô và nối aria-describedby", () => {
    renderPlain({ error: "Tệp của ca trước không còn — chọn lại tệp." });
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toBe("Tệp của ca trước không còn — chọn lại tệp.");
    expect(screen.getByLabelText("Sao kê").getAttribute("aria-describedby")).toBe(alert.id);
  });
});
