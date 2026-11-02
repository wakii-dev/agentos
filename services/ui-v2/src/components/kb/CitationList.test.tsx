import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { CitationList } from "@/components/kb/CitationList";
import { kbApi } from "@/lib/kbApi";
import type { KbCitation, KbDocumentSource } from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, documentSource: vi.fn() } };
});

function citation(over: Partial<KbCitation> = {}): KbCitation {
  return {
    chunk_id: 812, document_id: 41, doc_code: "QĐ-2026-015", title: "Quy định phụ cấp",
    section_path: "Phụ cấp › Phụ cấp · Trực đêm", section_label: "Phụ cấp · Trực đêm",
    page_from: 3, effective_from: "2026-01-01",
    snippet: "Nhân viên trực cuối tuần được phụ cấp 1.500.000 đồng mỗi tháng.",
    ...over,
  };
}

function source(over: Partial<KbDocumentSource> = {}): KbDocumentSource {
  return {
    document_id: 41, url: "https://minio.example/view", view_url: "https://minio.example/view",
    download_url: null, expires_in: 900, mime_type: "application/pdf",
    title: "Quy định phụ cấp", doc_code: "QĐ-2026-015", external_url: null, ...over,
  };
}

let tab: { opener: unknown; location: { replace: ReturnType<typeof vi.fn> }; close: ReturnType<typeof vi.fn> };

beforeEach(() => {
  vi.clearAllMocks();
  tab = { opener: {}, location: { replace: vi.fn() }, close: vi.fn() };
  vi.stubGlobal("open", vi.fn(() => tab));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("R-4 (#1) — trích dẫn gọn", () => {
  it("hiện `mã hiệu · tên` và dùng `section_label` cho dòng mục", () => {
    render(<CitationList citations={[citation()]} />);

    expect(screen.getByText("QĐ-2026-015 · Quy định phụ cấp")).toBeTruthy();
    const section = screen.getByText("Phụ cấp · Trực đêm");
    // Thang mục đầy đủ giữ trong `title` để tra khi cần, không chiếm chỗ trên màn.
    expect(section.getAttribute("title")).toBe("Phụ cấp › Phụ cấp · Trực đêm");
    expect(screen.getByText("trang 3 · hiệu lực từ 2026-01-01")).toBeTruthy();
  });

  it("THIẾU KHOÁ `section_label` (bản ghi cũ) ⇒ rơi về `section_path`, không hiện trống", () => {
    render(<CitationList citations={[citation({ section_label: undefined })]} />);

    expect(screen.getByText("Phụ cấp › Phụ cấp · Trực đêm")).toBeTruthy();
  });

  it("bấm Xem mở `view_url` (link inline), không phải link tải", async () => {
    vi.mocked(kbApi.documentSource).mockResolvedValue(source());
    render(<CitationList citations={[citation()]} />);

    fireEvent.click(screen.getByRole("button", { name: /^Xem văn bản gốc/ }));

    await waitFor(() => expect(tab.location.replace).toHaveBeenCalledWith("https://minio.example/view"));
    // opener bị cắt ⇒ tab mới không điều khiển được tab quản trị (tab-nabbing).
    expect(tab.opener).toBeNull();
  });

  it("R-14: URL trong đoạn trích thành link mở tab mới", () => {
    render(<CitationList citations={[citation({ snippet: "Xem thêm tại https://qms.example.com/a." })]} />);

    const a = screen.getByRole("link", { name: "https://qms.example.com/a" });
    expect(a.getAttribute("target")).toBe("_blank");
    expect(a.getAttribute("rel")).toBe("noopener noreferrer");
  });
});

describe("đoạn trích có bảng markdown (#1705)", () => {
  it("bảng dồn một dòng ⇒ mỗi hàng một dòng, không còn | và ---", () => {
    const { container } = render(<CitationList citations={[citation({
      snippet: "…mức hỗ trợ: |Khoảng cách|Định mức| |---|---| |Trên 200km/chiều|400.000 đồng/lần| |Từ 101 – 200km/chiều|300.000 đồng/lần|",
    })]} />);

    expect(screen.getByText("Khoảng cách · Định mức")).toBeTruthy();
    expect(screen.getByText("Trên 200km/chiều · 400.000 đồng/lần")).toBeTruthy();
    const text = container.querySelector("li p.leading-5")!.textContent!;
    expect(text).not.toMatch(/\||---/);
  });

  it("#1731: bảng nhiều hàng KHÔNG bị cắt 3 dòng — đủ các hàng định mức; văn xuôi một dòng vẫn cắt 3 dòng", () => {
    const { container, unmount } = render(<CitationList citations={[citation({
      snippet: "…mức hỗ trợ: |Khoảng cách|Định mức| |---|---| |Trên 200km/chiều|400.000 đồng/lần| |Từ 101 – 200km/chiều|300.000 đồng/lần| |Đến 100km/chiều|200.000 đồng/lần|",
    })]} />);
    const p = container.querySelector("li p.leading-5")!;
    expect(p.className).not.toContain("line-clamp");
    expect(p.querySelectorAll("span.block").length).toBeGreaterThan(3);
    expect(screen.getByText("Đến 100km/chiều · 200.000 đồng/lần")).toBeTruthy();
    unmount();

    const prose = render(<CitationList citations={[citation({ snippet: "Nhân viên trực cuối tuần được phụ cấp 1.500.000 đồng mỗi tháng." })]} />);
    expect(prose.container.querySelector("li p.leading-5")!.className).toContain("line-clamp-3");
  });

  it("đoạn trích bị cắt giữa hàng `---` ⇒ hiện nguyên văn, đủ mọi số tiền (không bỏ ô âm thầm)", () => {
    const snippet = "…---|---| |Trên 200km|400.000 đồng| |Dưới|200.000|";
    const { container } = render(<CitationList citations={[citation({ snippet })]} />);

    const text = container.querySelector("li p.leading-5")!.textContent!;
    expect(text).toContain("400.000 đồng");
    expect(text).toContain("200.000");
    expect(text).toContain("Dưới");
  });
});

describe("R-5 (kb-quality-wave-2) — không toạ độ ô trên bề mặt nào", () => {
  /**
   * Bản sửa thật ở backend (`section_label` dựng sạch + `scrub_frame` dọn frame
   * trước khi ghi `kb_message`). Các ca dưới đây là những dòng FE vẫn đọc được mà
   * backfill chưa chạm: `kb_message`/`kb_answer_cache` ghi TRƯỚC đợt này, và
   * đường đọc FAQ của màn quản trị (TD-04xx). Gỡ `withoutCellCoords` khỏi
   * `CitationList` ⇒ cả khối này đỏ.
   */
  it("`section_label` RỖNG (backend: cả thang mục chỉ là địa chỉ ô) ⇒ KHÔNG in `section_path` thô", () => {
    render(<CitationList citations={[citation({
      section_label: "", section_path: "dòng 154",
    })]} />);

    // Đây chính là lỗ R-5: `||` cũ coi "" là falsy rồi in nguyên "dòng 154".
    expect(screen.queryByText("dòng 154")).toBeNull();
    expect(screen.queryByText(/dòng \d/)).toBeNull();
  });

  it("dòng cũ có toạ độ trong `section_label` ⇒ nhãn hiện ra đã sạch", () => {
    render(<CitationList citations={[citation({
      section_label: "Bảng tổng hợp hỏi đáp · dòng 154",
      section_path: "Hỏi đáp › Bảng tổng hợp hỏi đáp · dòng 154",
    })]} />);

    expect(screen.getByText("Bảng tổng hợp hỏi đáp")).toBeTruthy();
    expect(screen.queryByText(/dòng 154/)).toBeNull();
  });

  it("`title` (thang mục đầy đủ) cũng là bề mặt người dùng ⇒ cũng sạch toạ độ", () => {
    render(<CitationList citations={[citation({
      section_label: "Bảng phí",
      section_path: "Biểu phí › Bảng phí · dòng 12",
    })]} />);

    const section = screen.getByText("Bảng phí");
    expect(section.getAttribute("title")).toBe("Biểu phí › Bảng phí");
    expect(section.getAttribute("title")).not.toMatch(/dòng \d/);
  });

  it("`title` trùng nhãn ⇒ không gắn tooltip lặp chữ", () => {
    render(<CitationList citations={[citation({
      section_label: "Bảng phí", section_path: "Bảng phí · dòng 12",
    })]} />);

    expect(screen.getByText("Bảng phí").getAttribute("title")).toBeNull();
  });

  it("đoạn trích (R-5 b) của dòng cũ cũng mất toạ độ, GIỮ con số của nội dung", () => {
    render(<CitationList citations={[citation({
      snippet: "Mức phụ cấp ghi ở dòng 4 là 1.500.000 đồng.",
    })]} />);

    expect(screen.getByText("Mức phụ cấp ghi là 1.500.000 đồng.")).toBeTruthy();
    expect(screen.queryByText(/dòng 4/)).toBeNull();
  });

  it("TÊN cột không bị coi là toạ độ (R-3 — đó là cách người ta gọi dữ liệu)", () => {
    render(<CitationList citations={[citation({
      section_label: "Bảng lương · cột Mức (VNĐ)",
      snippet: "Xem cột Mức (VNĐ) của bảng lương.",
    })]} />);

    expect(screen.getByText("Bảng lương · cột Mức (VNĐ)")).toBeTruthy();
    expect(screen.getByText("Xem cột Mức (VNĐ) của bảng lương.")).toBeTruthy();
  });

  it("đoạn trích chỉ còn toạ độ ⇒ bỏ hẳn dòng trích, không để khối rỗng", () => {
    const { container } = render(<CitationList citations={[citation({ snippet: "dòng 12" })]} />);

    expect(screen.queryByText(/dòng 12/)).toBeNull();
    expect(container.querySelector(".line-clamp-3")).toBeNull();
  });
});

describe("R-5 (#4) — chỉ xem, trừ khi backend cấp link tải", () => {
  it("`download_url === null` ⇒ KHÔNG có nút Tải về sau khi đã lấy link", async () => {
    vi.mocked(kbApi.documentSource).mockResolvedValue(source({ download_url: null }));
    render(<CitationList citations={[citation()]} />);

    fireEvent.click(screen.getByRole("button", { name: /^Xem văn bản gốc/ }));
    await waitFor(() => expect(kbApi.documentSource).toHaveBeenCalledWith(41));

    expect(screen.queryByRole("button", { name: /^Tải về văn bản/ })).toBeNull();
  });

  it("có `download_url` ⇒ hiện nút Tải về, bấm mở ĐÚNG link tải", async () => {
    vi.mocked(kbApi.documentSource).mockResolvedValue(
      source({ download_url: "https://minio.example/download" }),
    );
    render(<CitationList citations={[citation()]} />);

    fireEvent.click(screen.getByRole("button", { name: /^Xem văn bản gốc/ }));
    const dl = await screen.findByRole("button", { name: /^Tải về văn bản/ });

    tab.location.replace.mockClear();
    fireEvent.click(dl);
    await waitFor(() => expect(tab.location.replace).toHaveBeenCalledWith("https://minio.example/download"));
  });

  it("gọi /source lỗi ⇒ báo rõ, đóng tab vừa mở (không để tab trắng)", async () => {
    vi.mocked(kbApi.documentSource).mockRejectedValue(new Error("403"));
    render(<CitationList citations={[citation()]} />);

    fireEvent.click(screen.getByRole("button", { name: /^Xem văn bản gốc/ }));

    expect(await screen.findByText(/không thuộc nhóm được xem văn bản này/)).toBeTruthy();
    expect(tab.close).toHaveBeenCalled();
  });
});
