/**
 * Xem trước ảnh (spec run-form-inputs-image-preview R-4, R-5): loại theo đuôi / Content-Type,
 * `<img>` từ blob URL (alt = tên file, thu hồi khi đóng), cùng ngưỡng dung lượng + câu lỗi.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ArtifactPreviewButton } from "./ArtifactPreviewButton";
import { ImagePreview } from "./ImagePreview";
import { imageMime, MAX_PREVIEW_BYTES, PreviewError, previewKind } from "@/lib/artifactPreview/kinds";
import { fetchPreviewBytes } from "@/lib/artifactPreview/fetchBytes";
import { blobSource } from "@/lib/artifactPreview/source";
import * as load from "@/lib/artifactPreview/load";

vi.mock("@/lib/artifactPreview/load", () => ({ loadPreview: vi.fn() }));
vi.mock("@/components/runs/useArtifactDownload", () => ({
  useFileDownload: () => ({ start: vi.fn(), pending: false, error: null }),
}));
const loadMock = vi.mocked(load.loadPreview);

const createUrl = vi.fn(() => "blob:preview-1");
const revokeUrl = vi.fn();
beforeEach(() => {
  loadMock.mockReset();
  createUrl.mockClear();
  revokeUrl.mockClear();
  Object.assign(URL, { createObjectURL: createUrl, revokeObjectURL: revokeUrl });
});
afterEach(() => vi.useRealTimers());

describe("loại ảnh", () => {
  it("PNG/JPEG/WebP theo đuôi hoặc (không đuôi) theo Content-Type; SVG không xem trước", () => {
    for (const n of ["a.png", "b.JPG", "c.jpeg", "d.webp"]) expect(previewKind(n)).toBe("image");
    expect(previewKind("bang-chung", "image/png")).toBe("image");
    expect(previewKind("bang-chung", "image/webp; q=1")).toBe("image");
    expect(previewKind("a.svg", "image/svg+xml")).toBeNull();
    expect(previewKind("noext", "image/svg+xml")).toBeNull();
    expect(imageMime("x.jpg")).toBe("image/jpeg");
    expect(imageMime("x", "image/webp")).toBe("image/webp");
    expect(imageMime("x.gif")).toBeNull();
  });
});

describe("ImagePreview", () => {
  it("vẽ <img> từ blob URL, alt = tên file; đóng ⇒ thu hồi URL", () => {
    const { unmount } = render(<ImagePreview bytes={new ArrayBuffer(4)} mime="image/png" name="bang-chung.png" onInvalid={() => {}} />);
    const img = screen.getByRole("img", { name: "bang-chung.png" }) as HTMLImageElement;
    expect(img.getAttribute("src")).toBe("blob:preview-1");
    unmount();
    expect(revokeUrl).toHaveBeenCalledWith("blob:preview-1");
  });

  it("ảnh không giải mã được ⇒ invalid_file cho hộp thoại", () => {
    const onInvalid = vi.fn();
    render(<ImagePreview bytes={new ArrayBuffer(4)} mime="image/png" name="hong.png" onInvalid={onInvalid} />);
    fireEvent.error(screen.getByRole("img"));
    expect(onInvalid.mock.calls[0][0]).toMatchObject({ code: "invalid_file" });
  });

  it("artifact ảnh của lượt chạy có nút Xem trước, mở hộp thoại với ảnh (R-5)", async () => {
    loadMock.mockResolvedValue({ kind: "image", bytes: new ArrayBuffer(4), mime: "image/png" });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}>
      <ArtifactPreviewButton artifact={{ artifact_id: 9, name: "evidence" }} contentType="image/png" />
    </QueryClientProvider>);
    await userEvent.setup().click(screen.getByRole("button", { name: "Xem trước evidence" }));
    expect(await screen.findByRole("img", { name: "evidence" })).toBeTruthy();
    expect(loadMock).toHaveBeenCalledWith(expect.objectContaining({ key: "artifact:9" }), "image", expect.anything());
  });

  it("ảnh quá ngưỡng ⇒ câu lỗi 'File lớn hơn …' như các loại khác", async () => {
    loadMock.mockRejectedValue(new PreviewError("too_large"));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}>
      <ArtifactPreviewButton artifact={{ artifact_id: 10, name: "to.jpg" }} />
    </QueryClientProvider>);
    await userEvent.setup().click(screen.getByRole("button", { name: "Xem trước to.jpg" }));
    expect(await screen.findByText(/File lớn hơn .* nên không xem trước trong trang được/)).toBeTruthy();
  });
});

describe("blobSource — nguồn trả thẳng nội dung qua typed client", () => {
  it("cùng ngưỡng dung lượng: blob lớn hơn MAX_PREVIEW_BYTES ⇒ too_large", async () => {
    const big = { size: MAX_PREVIEW_BYTES + 1, arrayBuffer: async () => new ArrayBuffer(0) } as unknown as Blob;
    await expect(fetchPreviewBytes(blobSource("k", "a.png", "image/png", async () => big)))
      .rejects.toMatchObject({ code: "too_large" });
  });

  it("lỗi client ⇒ download_failed; blob nhỏ ⇒ trả byte", async () => {
    await expect(fetchPreviewBytes(blobSource("k", "a.png", null, async () => { throw new Error("404"); })))
      .rejects.toMatchObject({ code: "download_failed" });
    const small = new Blob([new Uint8Array([1, 2, 3])], { type: "image/png" });
    const bytes = await fetchPreviewBytes(blobSource("k", "a.png", null, async () => small));
    expect(bytes.byteLength).toBe(3);
  });

  it("Tải về: getUrl trả blob URL và thu hồi sau thời hạn", async () => {
    vi.useFakeTimers();
    const url = await blobSource("k", "a.png", null, async () => new Blob(["x"])).getUrl();
    expect(url).toBe("blob:preview-1");
    vi.advanceTimersByTime(60_000);
    expect(revokeUrl).toHaveBeenCalledWith("blob:preview-1");
  });
});
