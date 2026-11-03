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

function renderField(stored: StoredTemplateVersion | null) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RunFileField input={INPUT} stored={stored} uploading={false} disabled={false} onFiles={() => undefined} />
    </QueryClientProvider>,
  );
}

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
    const tab = { location: { href: "" }, opener: {}, close: vi.fn() } as unknown as Window;
    const open = vi.spyOn(window, "open").mockReturnValue(tab);
    const user = userEvent.setup();
    renderField(STORED);
    await user.click(screen.getByRole("button", { name: "Tải về d02.xlsx" }));
    await waitFor(() => expect(tab.location.href).toBe("https://files.test/d02?sig=1"));
    expect(call).toHaveBeenCalledWith(LINK_PATH);
    open.mockRestore();
  });

  it("không có mẫu đã lưu ⇒ không có nút xem/tải", () => {
    renderField(null);
    expect(screen.queryByRole("button", { name: /Xem trước|Tải về/ })).toBeNull();
  });
});
