import { describe, expect, it, vi } from "vitest";
import { MAX_PREVIEW_COLS, MAX_PREVIEW_ROWS, MAX_UNZIPPED_BYTES, PreviewError, previewKind } from "./kinds";
import { parseCsv, parseCsvText, parseXlsx, toPreviewSheet } from "./parseSheets";
import { parseDocx, sanitizePreviewHtml } from "./parseDocx";
import { assertSafeZip } from "./zipGuard";
import { fetchPreviewBytes } from "./fetchBytes";
import { artifactSource } from "./source";
import { makeDocx, makeXlsx, makeZipDeclaring } from "@/test/artifactPreviewKit";

const bytesOf = (s: string) => new TextEncoder().encode(s).buffer as ArrayBuffer;

describe("previewKind", () => {
  it("nhận loại theo đuôi, không phân biệt hoa thường", () => {
    expect(previewKind("Bao-cao.PDF")).toBe("pdf");
    expect(previewKind("a.docx")).toBe("docx");
    expect(previewKind("kq.v2.xlsx")).toBe("xlsx");
    expect(previewKind("x.csv")).toBe("csv");
  });
  it("loại khác (kể cả .doc/.xls cũ, .zip) ⇒ null; không đuôi thì dùng Content-Type", () => {
    for (const n of ["a.doc", "a.xls", "a.zip", "a.exe", "noext", ""]) expect(previewKind(n)).toBeNull();
    expect(previewKind("noext", "application/pdf; charset=binary")).toBe("pdf");
    expect(previewKind("noext", "application/octet-stream")).toBeNull();
    expect(previewKind("a.exe", "application/pdf")).toBeNull();
  });
});

describe("sanitizePreviewHtml", () => {
  const payloads = [
    '<img src=x onerror="alert(1)">', "<script>alert(1)</script>", '<a href="javascript:alert(1)">x</a>',
    '<iframe src="https://evil.test"></iframe>', "<style>body{display:none}</style>",
    '<svg onload="alert(1)"></svg>', '<p onclick="alert(1)">hi</p>', '<img src="https://evil.test/track.png">',
  ];
  it.each(payloads)("loại payload XSS: %s", async (dirty) => {
    const clean = await sanitizePreviewHtml(dirty);
    expect(clean).not.toMatch(/<script|<iframe|<style|<svg|onerror|onload|onclick|javascript:|evil\.test/i);
  });
  it("ảnh svg nhúng (data:image/svg+xml) bị gỡ, ảnh raster nhúng được giữ (#1746)", async () => {
    const svg = await sanitizePreviewHtml('<p>a</p><img src="data:image/svg+xml;base64,PHN2Zy8+" alt="x">');
    expect(svg).not.toMatch(/<img|svg/i);
    expect(svg).toContain("<p>a</p>");
    const png = await sanitizePreviewHtml('<img src="data:image/png;base64,iVBORw0KGgo=" alt="x">');
    expect(png).toMatch(/<img[^>]+src="data:image\/png;base64,/);
  });
  it("hook của xem trước KHÔNG rò sang dompurify mặc định của ứng dụng (#1746)", async () => {
    await sanitizePreviewHtml("<p>khởi tạo bộ lọc riêng</p>");
    const { default: DOMPurify } = await import("dompurify");
    const out = DOMPurify.sanitize('<a href="https://ok.test/x">l</a><img src="https://ok.test/p.png">');
    expect(out).not.toMatch(/target=|noopener/); // không bị ép tab mới
    expect(out).toMatch(/<img/); // không bị gỡ ảnh ngoài
  });
  it("giữ nội dung hợp lệ và ép liên kết mở tab mới an toàn", async () => {
    const clean = await sanitizePreviewHtml('<h1>Tiêu đề</h1><p>a <strong>b</strong></p><a href="https://ok.test/x">l</a>');
    expect(clean).toContain("<h1>Tiêu đề</h1>");
    expect(clean).toContain("<strong>b</strong>");
    expect(clean).toMatch(/href="https:\/\/ok\.test\/x"/);
    expect(clean).toMatch(/rel="noopener noreferrer"/);
    expect(clean).toMatch(/target="_blank"/);
  });
});

describe("parseDocx", () => {
  it("đọc đoạn văn", async () => {
    const m = await parseDocx(await makeDocx(["Xin chào", "Dòng hai"]));
    expect(m.html).toContain("Xin chào");
    expect(m.html).toContain("Dòng hai");
  });
  it("chữ chứa thẻ bị thoát, liên kết javascript: trong docx bị loại", async () => {
    const m = await parseDocx(await makeDocx(["<script>alert(1)</script><img src=x onerror=alert(1)>"],
      { text: "bấm", target: "javascript:alert(1)" }));
    const dom = new DOMParser().parseFromString(m.html, "text/html");
    expect(dom.querySelectorAll("script, img, iframe").length).toBe(0);
    expect(dom.body.innerHTML).not.toMatch(/javascript:/i);
    expect(dom.querySelector("a")?.hasAttribute("href")).toBe(false);
    // Thẻ trong chữ của file chỉ là CHỮ, không thành phần tử.
    expect(dom.body.textContent).toContain("<script>alert(1)</script>");
    expect(dom.body.textContent).toContain("bấm");
  });
  it("file không phải docx ⇒ invalid_file", async () => {
    await expect(parseDocx(bytesOf("không phải zip"))).rejects.toMatchObject({ code: "invalid_file" });
  });
});

describe("parseXlsx", () => {
  it("đọc nhiều sheet theo thứ tự", async () => {
    const m = await parseXlsx(await makeXlsx([
      { name: "Tong hop", rows: [["Ma", "SL"], ["A1", 5]] },
      { name: "Chi tiet", rows: [["x"]] },
    ]));
    expect(m.sheets.map((s) => s.name)).toEqual(["Tong hop", "Chi tiet"]);
    expect(m.sheets[0].rows).toEqual([["Ma", "SL"], ["A1", "5"]]);
  });
  it("file không phải xlsx ⇒ invalid_file", async () => {
    await expect(parseXlsx(bytesOf("nope"))).rejects.toBeInstanceOf(PreviewError);
  });
});

describe("giới hạn hiển thị", () => {
  it("cắt dòng/cột và báo số còn lại", () => {
    const data = Array.from({ length: MAX_PREVIEW_ROWS + 7 }, (_, r) =>
      Array.from({ length: MAX_PREVIEW_COLS + 3 }, (_, c) => `${r}:${c}`));
    const s = toPreviewSheet("S", data);
    expect(s.rows).toHaveLength(MAX_PREVIEW_ROWS);
    expect(s.rows[0]).toHaveLength(MAX_PREVIEW_COLS);
    expect(s.hiddenRows).toBe(7);
    expect(s.hiddenCols).toBe(3);
  });
  it("không cắt khi vừa ngưỡng", () => {
    const s = toPreviewSheet("S", Array.from({ length: MAX_PREVIEW_ROWS }, () => ["a"]));
    expect([s.hiddenRows, s.hiddenCols]).toEqual([0, 0]);
  });
});

describe("CSV", () => {
  it("ngoặc kép, dấu phẩy và xuống dòng trong ô, BOM", () => {
    expect(parseCsvText('\uFEFFa,b\r\n"x,1","dòng\n2"\n"q""r",z')).toEqual([["a", "b"], ["x,1", "dòng\n2"], ['q"r', "z"]]);
  });
  it("tự nhận dấu chấm phẩy", () => {
    expect(parseCsv(bytesOf("a;b\n1;2"), "f").sheets[0].rows).toEqual([["a", "b"], ["1", "2"]]);
  });
});

describe("zipGuard", () => {
  it("chặn zip khai báo giải nén vượt ngưỡng (zip-bomb), cho qua zip thường", async () => {
    await expect(parseDocx(await makeZipDeclaring(MAX_UNZIPPED_BYTES + 1))).rejects.toMatchObject({ code: "unzip_too_large" });
    await expect(parseXlsx(await makeZipDeclaring(MAX_UNZIPPED_BYTES + 1))).rejects.toMatchObject({ code: "unzip_too_large" });
    expect(() => assertSafeZip(bytesOf("PK"))).toThrow(PreviewError);
    expect(() => assertSafeZip(new ArrayBuffer(0))).toThrow(PreviewError);
  });
});

vi.mock("@/lib/teachRunResultApi", () => ({ teachRunResultApi: { downloadUrl: vi.fn(async () => "https://files.test/a?sig=1") } }));

describe("fetchPreviewBytes", () => {
  const stream = (chunks: number[], headers: Record<string, string> = {}) => new Response(
    new ReadableStream({ start(c) { chunks.forEach((n) => c.enqueue(new Uint8Array(n))); c.close(); } }), { headers });
  it("không gửi credential tới link ký sẵn và trả đúng byte", async () => {
    const f = vi.fn(async () => stream([3, 4]));
    vi.stubGlobal("fetch", f);
    const out = await fetchPreviewBytes(artifactSource({ artifact_id: 1 }));
    expect(out.byteLength).toBe(7);
    expect(f).toHaveBeenCalledWith("https://files.test/a?sig=1", expect.objectContaining({ credentials: "omit" }));
  });
  it("từ chối sớm theo Content-Length, và theo đếm byte khi header thiếu/khai sai", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => stream([1], { "content-length": "999" })));
    await expect(fetchPreviewBytes(artifactSource({ artifact_id: 1 }), undefined, 100)).rejects.toMatchObject({ code: "too_large" });
    vi.stubGlobal("fetch", vi.fn(async () => stream([60, 60])));
    await expect(fetchPreviewBytes(artifactSource({ artifact_id: 1 }), undefined, 100)).rejects.toMatchObject({ code: "too_large" });
  });
  it("HTTP lỗi / lỗi mạng ⇒ download_failed", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("x", { status: 403 })));
    await expect(fetchPreviewBytes(artifactSource({ artifact_id: 1 }))).rejects.toMatchObject({ code: "download_failed" });
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    await expect(fetchPreviewBytes(artifactSource({ artifact_id: 1 }))).rejects.toMatchObject({ code: "download_failed" });
  });
  it("mọi nguồn dùng chung bộ tải: xin link qua getUrl của nguồn", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => stream([5])));
    const getUrl = vi.fn(async () => "https://files.test/tpl?sig=2");
    const out = await fetchPreviewBytes({ key: "stored-template:wf:mau:1", name: "mau.xlsx", getUrl });
    expect(out.byteLength).toBe(5);
    expect(getUrl).toHaveBeenCalledTimes(1);
  });
});
