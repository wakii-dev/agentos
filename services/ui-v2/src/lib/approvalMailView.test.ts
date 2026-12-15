import { describe, expect, it } from "vitest";
import { attachmentNameOf, mailLineOf, mailViewOf } from "@/lib/approvalMailView";
import type { Approval } from "@/lib/approvalsApi";

const withView = (mail_view: unknown): Approval =>
  ({ approval_id: "ap_1", run_id: "run_1", step_id: "approve_send", status: "pending", payload: { mail_view } }) as Approval;

describe("mailViewOf — đọc payload.mail_view phòng thủ (approval-mail-card R-2)", () => {
  it("đọc đủ: người nhận, CC, tiêu đề, TÊN tệp (không còn đường dẫn), ghi chú", () => {
    const view = mailViewOf(withView({
      to: ["dieppnn@fpt.com", "b@fpt.com"], cc: ["thuyptt45@fpt.com"], subject: " Hỗ trợ xuất data ",
      attachments: ["minio://agentos-ci/tenants/long_chau/mcp/jira-files/ingest/run_x/Test.xlsx"],
      note: "Không cần confirm.\nLink ticket: https://reqs.frt.vn/browse/TADS-1",
    }));
    expect(view).toEqual({
      to: ["dieppnn@fpt.com", "b@fpt.com"], cc: ["thuyptt45@fpt.com"], subject: "Hỗ trợ xuất data",
      attachments: ["Test.xlsx"], note: "Không cần confirm.\nLink ticket: https://reqs.frt.vn/browse/TADS-1",
    });
  });

  it("to/cc nhận cả một chuỗi; tệp nhận {filename|name|ref}; bỏ rỗng và trùng", () => {
    const view = mailViewOf(withView({
      to: "a@x.vn, b@x.vn; a@x.vn", cc: "", subject: "S",
      attachments: [{ ref: "minio://b/k/one.pdf", filename: "Báo cáo.pdf" }, { name: "two.csv" }, { ref: "s3://b/three.txt" }, 5, null],
    }));
    expect(view?.to).toEqual(["a@x.vn", "b@x.vn"]);
    expect(view?.cc).toEqual([]);
    expect(view?.attachments).toEqual(["Báo cáo.pdf", "two.csv", "three.txt"]);
    expect(view?.note).toBeNull();
  });

  it.each([
    ["vắng", undefined], ["chuỗi", "không phải object"], ["mảng", [1]], ["rỗng", {}],
    ["chỉ có CC + ghi chú (thiếu cả người nhận lẫn tiêu đề)", { cc: ["a@x.vn"], note: "x" }],
    ["sai kiểu", { to: 5, subject: {} }],
  ])("%s ⇒ null (phiếu hiển thị như cũ)", (_name, mail_view) => {
    expect(mailViewOf(withView(mail_view))).toBeNull();
  });

  it("phiếu không có payload ⇒ null", () => {
    expect(mailViewOf(null)).toBeNull();
    expect(mailViewOf({ approval_id: "a", run_id: "r", step_id: "s", status: "pending" } as Approval)).toBeNull();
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

describe("mailLineOf — dòng phụ của danh sách", () => {
  it("Tới <người nhận> · <tiêu đề>; thiếu phần nào bỏ phần đó; không có gì ⇒ null", () => {
    expect(mailLineOf(mailViewOf(withView({ to: ["a@x.vn", "b@x.vn"], subject: "Chào" })))).toBe("Tới a@x.vn, b@x.vn · Chào");
    expect(mailLineOf(mailViewOf(withView({ to: ["a@x.vn"] })))).toBe("Tới a@x.vn");
    expect(mailLineOf(mailViewOf(withView({ subject: "Chào" })))).toBe("Chào");
    expect(mailLineOf(null)).toBeNull();
  });
});
