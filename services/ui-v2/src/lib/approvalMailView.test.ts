import { describe, expect, it } from "vitest";
import { attachmentNameOf, mailOpenTitleOf, mailTitleOf, mailViewOf } from "@/lib/approvalMailView";
import type { Approval } from "@/lib/approvalsApi";

const withView = (mail_view: unknown): Approval =>
  ({ approval_id: "ap_1", run_id: "run_1", step_id: "approve_send", status: "pending", payload: { mail_view } }) as Approval;

describe("mailViewOf — đọc payload.mail_view phòng thủ (approval-mail-card R-2)", () => {
  it("đọc đủ: người nhận, CC, tiêu đề, TÊN tệp (không còn đường dẫn), mã ticket", () => {
    const view = mailViewOf(withView({
      to: ["dieppnn@fpt.com", "b@fpt.com"], cc: ["thuyptt45@fpt.com"], subject: " Hỗ trợ xuất data ",
      attachments: ["minio://agentos-ci/tenants/long_chau/mcp/jira-files/ingest/run_x/Test.xlsx"],
      ticket_key: " TADS-68989 ",
    }));
    expect(view).toEqual({
      to: ["dieppnn@fpt.com", "b@fpt.com"], cc: ["thuyptt45@fpt.com"], subject: "Hỗ trợ xuất data",
      attachments: ["Test.xlsx"], ticketKey: "TADS-68989",
    });
  });

  it("không còn đọc `note`: khoá cũ trong payload bị bỏ qua", () => {
    const view = mailViewOf(withView({ to: ["a@x.vn"], subject: "S", note: "Ghi chú cũ" }));
    expect(view).not.toBeNull();
    expect(view).not.toHaveProperty("note");
  });

  it("to/cc nhận cả một chuỗi; tệp nhận {filename|name|ref}; bỏ rỗng và trùng", () => {
    const view = mailViewOf(withView({
      to: "a@x.vn, b@x.vn; a@x.vn", cc: "", subject: "S",
      attachments: [{ ref: "minio://b/k/one.pdf", filename: "Báo cáo.pdf" }, { name: "two.csv" }, { ref: "s3://b/three.txt" }, 5, null],
    }));
    expect(view?.to).toEqual(["a@x.vn", "b@x.vn"]);
    expect(view?.cc).toEqual([]);
    expect(view?.attachments).toEqual(["Báo cáo.pdf", "two.csv", "three.txt"]);
    expect(view?.ticketKey).toBeNull();
  });

  it.each([
    ["vắng", undefined], ["chuỗi", "không phải object"], ["mảng", [1]], ["rỗng", {}],
    ["chỉ có CC + mã ticket (thiếu cả người nhận lẫn tiêu đề)", { cc: ["a@x.vn"], ticket_key: "TADS-1" }],
    ["sai kiểu", { to: 5, subject: {} }],
  ])("%s ⇒ null (phiếu hiển thị như cũ)", (_name, mail_view) => {
    expect(mailViewOf(withView(mail_view))).toBeNull();
  });

  it("phiếu không có payload ⇒ null", () => {
    expect(mailViewOf(null)).toBeNull();
    expect(mailViewOf({ approval_id: "a", run_id: "r", step_id: "s", status: "pending" } as Approval)).toBeNull();
  });
});

describe("mailViewOf — ticket_key (approval-mail-row-reject-note R-1)", () => {
  const keyOf = (ticket_key: unknown) => mailViewOf(withView({ to: ["a@x.vn"], ticket_key }))?.ticketKey;

  it.each(["TADS-68989", "ab_c1-7", "A-1"])("%s khớp dạng mã ⇒ giữ", (key) => {
    expect(keyOf(key)).toBe(key);
  });

  it.each([
    ["null", null], ["vắng", undefined], ["rỗng", ""], ["toàn khoảng trắng", "   "], ["không có số", "TADS"],
    ["không có gạch", "TADS68989"], ["bắt đầu bằng số", "1ADS-5"], ["có chữ sau số", "TADS-12ab"],
    ["lẫn chữ khác", "xem TADS-12"], ["có khoảng trắng giữa", "TADS - 12"], ["sai kiểu", 12345], ["object", {}],
  ])("%s ⇒ null", (_name, value) => {
    expect(keyOf(value)).toBeNull();
  });
});

describe("mailTitleOf — tiêu đề phiếu thư (R-1)", () => {
  const view = (ticket_key: unknown) => mailViewOf(withView({ to: ["a@x.vn"], ticket_key }));

  it("có mã ⇒ [MÃ] - tiêu đề; không mã ⇒ tiêu đề nguyên", () => {
    expect(mailTitleOf(view("TADS-68989"), "Duyệt gửi thư")).toBe("[TADS-68989] - Duyệt gửi thư");
    expect(mailTitleOf(view(null), "Duyệt gửi thư")).toBe("Duyệt gửi thư");
    expect(mailTitleOf(view("không phải mã"), "Duyệt gửi thư")).toBe("Duyệt gửi thư");
  });

  it("tiêu đề đã chứa mã ⇒ không ghép lần hai (kể cả khác hoa thường)", () => {
    expect(mailTitleOf(view("TADS-1"), "[TADS-1] - Duyệt gửi thư")).toBe("[TADS-1] - Duyệt gửi thư");
    expect(mailTitleOf(view("TADS-1"), "duyệt tads-1")).toBe("duyệt tads-1");
  });

  it("không có khối thư ⇒ tiêu đề nguyên", () => {
    expect(mailTitleOf(null, "Phiếu khác")).toBe("Phiếu khác");
    expect(mailTitleOf(undefined, "Phiếu khác")).toBe("Phiếu khác");
  });
});

describe("mailOpenTitleOf — tên nút mở phiếu thư", () => {
  const viewOf = (mail_view: unknown) => mailViewOf(withView(mail_view))!;

  it("tiêu đề phiếu — Tiêu đề: … — To: …; thiếu phần nào bỏ phần đó", () => {
    expect(mailOpenTitleOf(viewOf({ to: ["a@x.vn", "b@x.vn"], subject: "Chào" }), "Duyệt gửi thư"))
      .toBe("Duyệt gửi thư — Tiêu đề: Chào — To: a@x.vn, b@x.vn");
    expect(mailOpenTitleOf(viewOf({ to: ["a@x.vn"] }), "Duyệt gửi thư")).toBe("Duyệt gửi thư — To: a@x.vn");
    expect(mailOpenTitleOf(viewOf({ subject: "Chào" }), "Duyệt gửi thư")).toBe("Duyệt gửi thư — Tiêu đề: Chào");
  });
});

describe("attachmentNameOf", () => {
  it.each([
    ["minio://agentos-ci/tenants/long_chau/mcp/jira-files/ingest/run_x/Test.xlsx", "Test.xlsx"],
    ["minio://b/k/Test.xlsx?versionId=3#frag", "Test.xlsx"],
    ["minio://b/k/B%C3%A1o%20c%C3%A1o.pdf", "Báo cáo.pdf"],
    ["C:\\tmp\\file.csv", "file.csv"],
    ["plain.txt", "plain.txt"],
    ["minio://b/k/%E0%A4%A.txt", "%E0%A4%A.txt"], // %xx hỏng ⇒ giữ nguyên, không ném lỗi
    ["///", "///"],
  ])("%s ⇒ %s", (ref, name) => {
    expect(attachmentNameOf(ref)).toBe(name);
  });
});
