import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MAX_PDF_PAGES, PdfPreview } from "./PdfPreview";

const render1 = vi.fn(() => ({ promise: Promise.resolve() }));
const destroy = vi.fn(async () => undefined);
let numPages = 3;
let fail = false;
const getDocument = vi.fn((_args: unknown) => ({
  destroy,
  promise: fail ? Promise.reject(new Error("bad pdf")) : Promise.resolve({
    numPages,
    getPage: async () => ({ getViewport: () => ({ width: 100, height: 140 }), render: render1 }),
  }),
}));
vi.mock("pdfjs-dist", () => ({ GlobalWorkerOptions: { workerSrc: "w.js" }, getDocument: (a: unknown) => getDocument(a) }));

beforeEach(() => { render1.mockClear(); destroy.mockClear(); getDocument.mockClear(); numPages = 3; fail = false; });

describe("PdfPreview", () => {
  it("vẽ mỗi trang một canvas có nhãn và dọn pdf.js khi đóng", async () => {
    const { container, unmount } = render(<PdfPreview bytes={new ArrayBuffer(8)} onInvalid={() => {}} />);
    await waitFor(() => expect(container.querySelectorAll("canvas")).toHaveLength(3));
    expect(screen.getByLabelText("Trang 2 / 3")).toBeTruthy();
    expect(getDocument.mock.calls[0][0]).toMatchObject({ enableXfa: false });
    unmount();
    expect(destroy).toHaveBeenCalled();
  });

  it("PDF dài chỉ vẽ tối đa MAX_PDF_PAGES trang và báo phần còn lại", async () => {
    numPages = MAX_PDF_PAGES + 5;
    const { container } = render(<PdfPreview bytes={new ArrayBuffer(8)} onInvalid={() => {}} />);
    await waitFor(() => expect(container.querySelectorAll("canvas")).toHaveLength(MAX_PDF_PAGES));
    expect(await screen.findByText("Còn 5 trang chưa hiện — tải về để xem đủ.")).toBeTruthy();
  });

  it("PDF hỏng ⇒ báo invalid_file cho hộp thoại", async () => {
    fail = true;
    const onInvalid = vi.fn();
    render(<PdfPreview bytes={new ArrayBuffer(8)} onInvalid={onInvalid} />);
    await waitFor(() => expect(onInvalid).toHaveBeenCalled());
    expect(onInvalid.mock.calls[0][0]).toMatchObject({ code: "invalid_file" });
  });
});
