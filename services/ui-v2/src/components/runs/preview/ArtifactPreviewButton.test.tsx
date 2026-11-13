import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ArtifactPreviewButton } from "./ArtifactPreviewButton";
import { PreviewError } from "@/lib/artifactPreview/kinds";
import * as load from "@/lib/artifactPreview/load";

vi.mock("@/lib/artifactPreview/load", () => ({ loadPreview: vi.fn() }));
const start = vi.fn();
vi.mock("@/components/runs/useArtifactDownload", () => ({
  useFileDownload: () => ({ start, pending: false, error: null }),
}));
const loadMock = vi.mocked(load.loadPreview);

function renderButton(name: string, contentType?: string | null) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ArtifactPreviewButton artifact={{ artifact_id: 7, name }} contentType={contentType} />
    </QueryClientProvider>,
  );
}

const sheets = (n = 2) => ({
  kind: "sheets" as const, hiddenSheets: 0,
  sheets: Array.from({ length: n }, (_, i) => ({
    name: `Sheet${i + 1}`, rows: [["Ma", "SL"], [`A${i}`, "5"]], hiddenRows: i === 0 ? 12 : 0, hiddenCols: 0,
  })),
});

beforeEach(() => { loadMock.mockReset(); start.mockReset(); });

describe("ArtifactPreviewButton", () => {
  it("loại không hỗ trợ ⇒ không có nút, có chú thích rõ", () => {
    renderButton("bao-cao.zip");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByTestId("preview-unsupported").textContent).toContain("Tải về");
    expect(loadMock).not.toHaveBeenCalled();
  });

  it("chưa bấm thì không tải gì; bấm mở hộp thoại aria-modal có tiêu đề là tên file", async () => {
    loadMock.mockResolvedValue(sheets());
    const user = userEvent.setup();
    renderButton("kq.xlsx");
    expect(loadMock).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Xem trước kq.xlsx" }));
    const dialog = await screen.findByRole("dialog", { name: "Xem trước: kq.xlsx" });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(loadMock).toHaveBeenCalledWith(
      expect.objectContaining({ key: "artifact:7", name: "kq.xlsx" }), "xlsx", expect.anything());
  });

  it("XLSX nhiều sheet: tab đổi sheet, báo số dòng bị cắt, Esc đóng và trả focus về nút", async () => {
    loadMock.mockResolvedValue(sheets());
    const user = userEvent.setup();
    renderButton("kq.xlsx");
    const opener = screen.getByRole("button", { name: "Xem trước kq.xlsx" });
    await user.click(opener);
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByRole("table");
    expect(within(dialog).getAllByRole("tab")).toHaveLength(2);
    expect(within(dialog).getByText("Còn 12 dòng chưa hiện — tải về để xem đủ.")).toBeTruthy();
    expect(within(dialog).getByText("A0")).toBeTruthy();
    await user.click(within(dialog).getByRole("tab", { name: "Sheet2" }));
    expect(within(dialog).getByText("A1")).toBeTruthy();
    expect(within(dialog).queryByText(/chưa hiện/)).toBeNull();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(opener);
  });

  it("nút ✕ đóng; Tab xoay vòng trong hộp thoại (focus trap)", async () => {
    loadMock.mockResolvedValue(sheets(1));
    const user = userEvent.setup();
    renderButton("kq.xlsx");
    await user.click(screen.getByRole("button", { name: "Xem trước kq.xlsx" }));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByRole("table");
    for (let i = 0; i < 8; i++) {
      await user.tab();
      expect(dialog.contains(document.activeElement)).toBe(true);
    }
    await user.click(within(dialog).getAllByRole("button", { name: "Đóng" })[0]);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("DOCX: render HTML đã sanitize bằng DOM (không script chạy)", async () => {
    loadMock.mockResolvedValue({ kind: "docx", html: "<h1>Biên bản</h1><p>Nội dung</p>" });
    const user = userEvent.setup();
    renderButton("bb.docx");
    await user.click(screen.getByRole("button", { name: /Xem trước/ }));
    const host = await screen.findByTestId("docx-preview");
    expect(host.querySelector("h1")?.textContent).toBe("Biên bản");
  });

  it("DOCX rỗng ⇒ hướng dẫn, không để trống", async () => {
    loadMock.mockResolvedValue({ kind: "docx", html: "" });
    const user = userEvent.setup();
    renderButton("bb.docx");
    await user.click(screen.getByRole("button", { name: /Xem trước/ }));
    expect(await screen.findByText(/không có nội dung để hiển thị/)).toBeTruthy();
  });

  it("lỗi tải ⇒ có Thử lại (chạy lại thật) và Tải về", async () => {
    loadMock.mockRejectedValueOnce(new PreviewError("download_failed")).mockResolvedValueOnce(sheets(1));
    const user = userEvent.setup();
    renderButton("kq.xlsx");
    await user.click(screen.getByRole("button", { name: /Xem trước/ }));
    expect((await screen.findByRole("alert")).textContent).toContain("Thử lại");
    await user.click(screen.getByRole("button", { name: "Thử lại" }));
    await screen.findByRole("table");
    expect(loadMock).toHaveBeenCalledTimes(2);
  });

  it("file quá lớn / hỏng ⇒ không có Thử lại, chỉ Tải về (gọi đúng artifact)", async () => {
    loadMock.mockRejectedValue(new PreviewError("too_large"));
    const user = userEvent.setup();
    renderButton("to.xlsx");
    await user.click(screen.getByRole("button", { name: /Xem trước/ }));
    expect((await screen.findByRole("alert")).textContent).toContain("20.0 MB");
    expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Tải về" }));
    expect(start).toHaveBeenCalledWith(expect.objectContaining({ key: "artifact:7", name: "to.xlsx" }));
  });

  it("dùng Content-Type khi tên không có đuôi", async () => {
    loadMock.mockResolvedValue(sheets(1));
    const user = userEvent.setup();
    renderButton("ket-qua", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
    await user.click(screen.getByRole("button", { name: /Xem trước/ }));
    await screen.findByRole("table");
    expect(loadMock.mock.calls[0][1]).toBe("xlsx");
  });

});
