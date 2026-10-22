import { describe, expect, it } from "vitest";
import { hasLink, linkifyTokens } from "@/lib/kbLinkify";

/** Gộp token link thành mảng href để assert ngắn. */
function links(raw: string): string[] {
  return linkifyTokens(raw).filter((t) => t.kind === "link").map((t) => (t as { href: string }).href);
}

/** Dựng lại chuỗi từ token — phải khớp bản gốc (không mất/không thêm ký tự). */
function rebuilt(raw: string): string {
  return linkifyTokens(raw).map((t) => t.value).join("");
}

describe("R-14 — chỉ http(s) được thành link", () => {
  it("javascript: KHÔNG bao giờ thành link", () => {
    const raw = 'Bấm vào javascript:alert("xss") để xem';
    expect(links(raw)).toEqual([]);
    expect(rebuilt(raw)).toBe(raw);
  });

  it("data: và file: cũng không thành link", () => {
    expect(links("data:text/html;base64,PHNjcmlwdD4=")).toEqual([]);
    expect(links("file:///etc/passwd")).toEqual([]);
  });

  it("http và https đều thành link, kể cả viết hoa scheme", () => {
    expect(links("xem https://qms.example.com/a")).toEqual(["https://qms.example.com/a"]);
    expect(links("xem http://qms.example.com/a")).toEqual(["http://qms.example.com/a"]);
    expect(links("xem HTTPS://QMS.example.com/a")).toEqual(["HTTPS://QMS.example.com/a"]);
  });

  it("chuỗi dính liền trước scheme không thành link (xhttp://…)", () => {
    expect(links("xhttp://example.com")).toEqual([]);
  });
});

describe("R-14 — dấu câu cuối không bị nuốt vào link", () => {
  it("dấu chấm cuối câu nằm NGOÀI link", () => {
    const raw = "Quy định ở https://qms.example.com/quy-dinh.";
    expect(links(raw)).toEqual(["https://qms.example.com/quy-dinh"]);
    // Dấu chấm vẫn còn trong chữ — không bị xoá, chỉ không thuộc link.
    expect(rebuilt(raw)).toBe(raw);
  });

  it("dấu phẩy, hai chấm, chấm hỏi, nháy kiểu Việt cũng vậy", () => {
    expect(links("xem https://a.vn/x, rồi https://b.vn/y?")).toEqual(["https://a.vn/x", "https://b.vn/y"]);
    expect(links("tại “https://a.vn/x”")).toEqual(["https://a.vn/x"]);
  });

  it("ngoặc đóng được GIỮ khi URL có ngoặc mở tương ứng", () => {
    // Link wiki có ngoặc là URL hợp lệ — cắt vô điều kiện sẽ làm hỏng chính nó.
    expect(links("xem https://vi.wikipedia.org/wiki/Thue_(kinh_te)")).toEqual([
      "https://vi.wikipedia.org/wiki/Thue_(kinh_te)",
    ]);
    // Không có ngoặc mở trong URL ⇒ ngoặc đóng là của câu.
    expect(links("(xem https://a.vn/x)")).toEqual(["https://a.vn/x"]);
  });
});

describe("R-14 — nhiều URL trong một đoạn", () => {
  it("tách HẾT, không dừng ở cái đầu tiên", () => {
    const raw = "Quy định https://a.vn/1 và biểu mẫu https://b.vn/2 và https://c.vn/3";
    expect(links(raw)).toEqual(["https://a.vn/1", "https://b.vn/2", "https://c.vn/3"]);
    expect(rebuilt(raw)).toBe(raw);
  });

  it("gọi nhiều lần vẫn ra cùng kết quả (regex `g` không giữ lastIndex)", () => {
    const raw = "https://a.vn/1 và https://b.vn/2";
    expect(links(raw)).toEqual(links(raw));
    expect(links(raw)).toHaveLength(2);
  });
});

describe("linkifyTokens — biên", () => {
  it("chuỗi rỗng ⇒ mảng rỗng; chuỗi không có URL ⇒ đúng một token chữ", () => {
    expect(linkifyTokens("")).toEqual([]);
    expect(linkifyTokens("không có link")).toEqual([{ kind: "text", value: "không có link" }]);
  });

  it("hasLink nói đúng có link hay không", () => {
    expect(hasLink("xem https://a.vn")).toBe(true);
    expect(hasLink("javascript:alert(1)")).toBe(false);
    expect(hasLink("")).toBe(false);
  });

  it("URL nằm cuối chuỗi, không có chữ theo sau", () => {
    expect(links("https://a.vn/x")).toEqual(["https://a.vn/x"]);
  });
});
