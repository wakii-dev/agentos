/**
 * #2776 (góp ý HR 3.1) — tab "Bản gốc":
 *  - khung PDF KHÔNG có `sandbox` (trình xem PDF của Chrome bị chặn trong khung `sandbox`);
 *  - "Mở tab mới" / "Tải về" xin link MỚI lúc bấm (link presigned chỉ sống 5 phút);
 *  - "Tải về" không mở tab (link tải là `attachment`: trang đứng nguyên, không để lại tab trắng);
 *  - xin link mới thất bại ⇒ có câu lỗi, tab trống được đóng.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DocumentSourcePreview } from "@/components/kb/DocumentSourcePreview";
import { kbApi } from "@/lib/kbApi";
import { ApiError } from "@/lib/http";
import type { KbDocument, KbDocumentSource } from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, documentSource: vi.fn() } };
});

const DOC = { id: 399, title: "Phụ cấp đi lại", object_key: "kb/fptshop/x/a.pdf" } as unknown as KbDocument;
const link = (n: number, mime = "application/pdf"): KbDocumentSource => ({
  url: `https://s3.example/view-${n}`, view_url: `https://s3.example/view-${n}`,
  download_url: `https://s3.example/dl-${n}`, mime_type: mime, expires_in: 300,
} as unknown as KbDocumentSource);

function renderPreview() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><DocumentSourcePreview doc={DOC} /></QueryClientProvider>);
}

describe("#2776 — xem bản gốc", () => {
  let tab: { opener: unknown; location: { href: string }; close: ReturnType<typeof vi.fn> };
  let assign: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    vi.clearAllMocks();
    tab = { opener: {}, location: { href: "" }, close: vi.fn() };
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("khung PDF không có sandbox (Chrome chặn trình xem PDF trong khung sandbox)", async () => {
    vi.mocked(kbApi.documentSource).mockResolvedValue(link(1));
    renderPreview();
    const frame = await screen.findByTitle("Bản gốc: Phụ cấp đi lại");
    expect(frame.getAttribute("src")).toBe("https://s3.example/view-1");
    expect(frame.hasAttribute("sandbox")).toBe(false);
    expect(frame.getAttribute("referrerpolicy")).toBe("no-referrer");
  });

  it("“Mở tab mới” và “Tải về” xin link MỚI lúc bấm, không dùng lại link cũ", async () => {
    vi.mocked(kbApi.documentSource).mockResolvedValueOnce(link(1))
      .mockResolvedValueOnce(link(2)).mockResolvedValueOnce(link(3));
    renderPreview();
    fireEvent.click(await screen.findByRole("button", { name: /Mở bản gốc trong tab mới/ }));
    await waitFor(() => expect(tab.location.href).toBe("https://s3.example/view-2"));
    expect(tab.opener).toBeNull();
    vi.mocked(window.open).mockClear();
    fireEvent.click(screen.getByRole("button", { name: /Tải về bản gốc/ }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://s3.example/dl-3"));
    expect(window.open).not.toHaveBeenCalled();
    expect(kbApi.documentSource).toHaveBeenCalledTimes(3);
  });

  it("xin link mới lỗi ⇒ báo lỗi và đóng tab trống", async () => {
    vi.mocked(kbApi.documentSource).mockResolvedValueOnce(link(1))
      .mockRejectedValueOnce(new Error("503"));
    renderPreview();
    fireEvent.click(await screen.findByRole("button", { name: /Mở bản gốc trong tab mới/ }));
    expect(await screen.findByText(/Không lấy được link mới/)).toBeTruthy();
    expect(tab.close).toHaveBeenCalled();
  });

  it("tab được mở NGAY lúc bấm, trước khi xin link (trình chặn popup chỉ cho mở đồng bộ)", async () => {
    let resolveLink: (v: KbDocumentSource) => void = () => {};
    vi.mocked(kbApi.documentSource).mockResolvedValueOnce(link(1))
      .mockReturnValueOnce(new Promise((r) => { resolveLink = r; }));
    renderPreview();
    fireEvent.click(await screen.findByRole("button", { name: /Mở bản gốc trong tab mới/ }));
    expect(window.open).toHaveBeenCalledWith("", "_blank");
    expect(tab.location.href).toBe("");
    resolveLink(link(2));
    await waitFor(() => expect(tab.location.href).toBe("https://s3.example/view-2"));
  });

  it("trình duyệt chặn tab mới ⇒ không xin link, nói cách cho phép", async () => {
    vi.mocked(kbApi.documentSource).mockResolvedValue(link(1));
    vi.mocked(window.open).mockReturnValue(null);
    renderPreview();
    fireEvent.click(await screen.findByRole("button", { name: /Mở bản gốc trong tab mới/ }));
    expect(await screen.findByText(/chặn cửa sổ mới/)).toBeTruthy();
    expect(kbApi.documentSource).toHaveBeenCalledTimes(1);
  });

  it("link tải mới bị thu hồi (null) hoặc 403 ⇒ câu “không thuộc nhóm”, không bảo thử lại", async () => {
    vi.mocked(kbApi.documentSource).mockResolvedValueOnce(link(1))
      .mockResolvedValueOnce({ ...link(2), download_url: null } as KbDocumentSource)
      .mockRejectedValueOnce(new ApiError(403, "Forbidden", "{}"));
    renderPreview();
    fireEvent.click(await screen.findByRole("button", { name: /Tải về bản gốc/ }));
    expect(await screen.findByText(/không thuộc nhóm được xem/)).toBeTruthy();
    expect(assign).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /Mở bản gốc trong tab mới/ }));
    await waitFor(() => expect(tab.close).toHaveBeenCalledTimes(1));
    expect(screen.queryByText(/Thử lại sau/)).toBeNull();
  });

  it("R-5: không được tải ⇒ không có nút “Tải về”; nhãn định dạng dễ đọc", async () => {
    vi.mocked(kbApi.documentSource).mockResolvedValue({ ...link(1), download_url: null } as KbDocumentSource);
    renderPreview();
    expect(await screen.findByText("PDF")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Tải về bản gốc/ })).toBeNull();
  });

  it("định dạng không nhúng được ⇒ không có khung, có ghi chú mở tab mới", async () => {
    vi.mocked(kbApi.documentSource).mockResolvedValue(
      link(1, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"));
    renderPreview();
    expect(await screen.findByText(/không xem được trong khung/)).toBeTruthy();
    expect(screen.queryByTitle(/Bản gốc:/)).toBeNull();
  });
});
