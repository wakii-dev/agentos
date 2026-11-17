/** "Xử lý (team AI)" (R-28): body PATCH chỉ chứa khoá đã đổi; mã việc rỗng ⇒ null (xoá). */
import { describe, expect, it } from "vitest";
import { buildTriagePatch } from "@/components/feedback/FeedbackTriagePanel";
import type { Feedback } from "@/lib/feedbackTypes";

const fb = { jira_key: "TADS-1" } as Feedback;

describe("buildTriagePatch", () => {
  it("không đổi gì ⇒ body rỗng (nút Cập nhật bị khoá)", () => {
    expect(buildTriagePatch(fb, { status: "", reply: "  ", workKey: "TADS-1" })).toEqual({});
  });
  it("chỉ gửi khoá đã đổi; lời nhắn được trim", () => {
    expect(buildTriagePatch(fb, { status: "resolved", reply: " Đã sửa ", workKey: "TADS-1" }))
      .toEqual({ status: "resolved", reply: "Đã sửa" });
  });
  it("đổi / xoá mã việc", () => {
    expect(buildTriagePatch(fb, { status: "", reply: "", workKey: "#2196" })).toEqual({ jira_key: "#2196" });
    expect(buildTriagePatch(fb, { status: "", reply: "", workKey: " " })).toEqual({ jira_key: null });
    expect(buildTriagePatch({ jira_key: null } as Feedback, { status: "", reply: "", workKey: "" })).toEqual({});
  });
});
