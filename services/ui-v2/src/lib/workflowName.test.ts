import { describe, expect, it } from "vitest";
import { setLocale } from "@/lib/i18n";
import { shortWorkflowId, workflowDisplayName } from "@/lib/workflowName";

describe("workflowDisplayName (#1778)", () => {
  it("tên thật ⇒ giữ nguyên (cắt khoảng trắng), là nội dung người dùng", () => {
    expect(workflowDisplayName("  Báo cáo  ", "wf_1")).toEqual({ text: "Báo cáo", isUserContent: true });
  });

  it("tên rỗng / khoảng trắng / thiếu ⇒ tên dự phòng kèm mã, không phải nội dung người dùng", () => {
    for (const name of ["", "   ", null, undefined]) {
      expect(workflowDisplayName(name, "wf_1")).toEqual({ text: "Quy trình chưa đặt tên (wf_1)", isUserContent: false });
    }
  });

  it("không có cả tên lẫn mã ⇒ “—” (không in “chưa đặt tên ()”)", () => {
    for (const id of ["", "  ", null, undefined]) {
      expect(workflowDisplayName("", id)).toEqual({ text: "—", isUserContent: false });
    }
  });

  it("mã dài được rút gọn: “…” + 12 ký tự cuối; mã ≤ 24 ký tự giữ nguyên", () => {
    expect(shortWorkflowId("cross_domain.fptshop_overview.v1")).toBe("…_overview.v1");
    expect(shortWorkflowId("a".repeat(24))).toBe("a".repeat(24));
  });

  it("đổi theo ngôn ngữ", async () => {
    await setLocale("en");
    expect(workflowDisplayName("", "wf_1").text).toBe("Unnamed workflow (wf_1)");
    await setLocale("vi");
  });
});
