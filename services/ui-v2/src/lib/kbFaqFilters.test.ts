import { describe, expect, it } from "vitest";
import type { KbFaq } from "@/lib/kbFaqTypes";
import type { KbLifecycleSetting } from "@/lib/kbLifecycleTypes";
import { cancelByText, roleLabelsFor } from "@/lib/kbFaqLabels";
import {
  DEFAULT_FAQ_STATE_FILTER, faqStateOf, groupByDocument, inLevel1, inLevel2, matchesViewFilters,
  serverFaqFilters,
} from "@/lib/kbFaqFilters";

const row = (over: Partial<KbFaq>): KbFaq => ({ id: 1, status: "candidate", ...over } as KbFaq);
const setting = (key: string, value: string, dept: string | null): KbLifecycleSetting =>
  ({ id: 1, shared: dept === null, department_slug: dept, key, value } as KbLifecycleSetting);

describe("roleLabelsFor (R-27)", () => {
  const settings = [
    setting("role_label_author", "Người soạn", null), setting("role_label_lead", "Trưởng", null),
    setting("role_label_author", "NV", "hr"), setting("role_label_lead", "HR Lead", "hr"),
  ];
  it("dòng của phòng ban → dòng dùng chung → mặc định", () => {
    expect(roleLabelsFor(settings, "hr")).toEqual({ author: "NV", lead: "HR Lead" });
    expect(roleLabelsFor(settings, "finance")).toEqual({ author: "Người soạn", lead: "Trưởng" });
    expect(roleLabelsFor(undefined, "hr")).toEqual({ author: "Nhân viên soạn", lead: "Trưởng bộ phận" });
  });
  it("cancel_by → nhãn vai", () => {
    const labels = { author: "NV", lead: "HR Lead" };
    expect(cancelByText("AUTHOR", labels)).toBe("NV");
    expect(cancelByText("LEAD", labels)).toBe("HR Lead");
    expect(cancelByText(null, labels)).toBe("—");
  });
});

describe("hàng chờ Cấp 1 / Cấp 2 (mockup inC1 / inC2)", () => {
  it("review_state null ⇒ ánh xạ thô từ status", () => {
    expect(faqStateOf(row({ status: "published", review_state: null }))).toBe("approved");
    expect(faqStateOf(row({ status: "rejected" }))).toBe("cancelled");
  });
  it("văn bản ở trạng thái cuối ⇒ không ở hàng chờ nào", () => {
    const r = row({ review_state: "pending", document_lifecycle: "superseded" });
    expect(inLevel1(r) || inLevel2(r)).toBe(false);
  });
  it("Mở + AI + chưa tra cứu ⇒ Cấp 1; Mở + đang tra cứu ⇒ Cấp 2", () => {
    expect(inLevel1(row({ review_state: "open", origin_kind: "AI" }))).toBe(true);
    const serving = row({ review_state: "open", origin_kind: "AI", document_serving: true });
    expect(inLevel1(serving)).toBe(false);
    expect(inLevel2(serving)).toBe(true);
  });
});

describe("serverFaqFilters / groupByDocument", () => {
  it("mã VB-… không đi lên server; limit = trần server", () => {
    expect(serverFaqFilters({ q: "VB-2026-1" }).q).toBeUndefined();
    expect(serverFaqFilters({ q: "12" })).toMatchObject({ q: "12", limit: 500 });
  });
  it("trạng thái đi lên server để lọc trước khi cắt trang (#3102)", () => {
    expect(serverFaqFilters({ state: "active" }).review_state).toEqual(["open", "pending"]);
    expect(serverFaqFilters({ state: "blocked" }).review_state).toEqual(["blocked"]);
    expect(serverFaqFilters({ state: "" }).review_state).toBeUndefined();
    expect(serverFaqFilters({}).review_state).toBeUndefined();
  });
  it("các bộ lọc R-50 còn lại cũng đi lên server (#3112)", () => {
    expect(serverFaqFilters({
      q: "VB-2026-00012-F002", origin_kind: "AI", cancel_by: "LEAD", cancel_reason_code: "KHAC",
      overridden: true, proposed_cancel: true,
    })).toMatchObject({
      display_code: "VB-2026-00012-F002", origin_kind: "AI", cancel_by: "LEAD",
      cancel_reason_code: "KHAC", gate_overridden: true, proposed_cancel: true,
    });
    const none = serverFaqFilters({ q: "nghỉ phép" });
    expect(none.display_code).toBeUndefined();
    expect(none.gate_overridden).toBeUndefined();
    expect(none.proposed_cancel).toBeUndefined();
  });
  it("nhóm giữ thứ tự xuất hiện", () => {
    const g = groupByDocument([row({ id: 1, source_document_id: 2 }), row({ id: 2, source_document_id: 1 }),
      row({ id: 3, source_document_id: 2 })]);
    expect(g.map((x) => [x.key, x.rows.length])).toEqual([["doc-2", 2], ["doc-1", 1]]);
  });
});

describe("bộ lọc trạng thái (R-50)", () => {
  const none = new Set<number>();
  const pass = (state: string, filter: string) =>
    matchesViewFilters(row({ review_state: state as KbFaq["review_state"] }), { state: filter as never }, none);
  it("“Còn hoạt động” (mặc định) = Mở + Chờ duyệt, không gồm Đã duyệt / Huỷ / Đã gỡ", () => {
    expect(DEFAULT_FAQ_STATE_FILTER).toBe("active");
    expect(["open", "pending", "approved", "cancelled", "removed"].filter((s) => pass(s, "active")))
      .toEqual(["open", "pending"]);
  });
  it("“” = mọi trạng thái; một trạng thái R-2 = đúng trạng thái đó", () => {
    expect(["open", "approved", "removed"].every((s) => pass(s, ""))).toBe(true);
    expect(pass("approved", "approved")).toBe(true);
    expect(pass("open", "approved")).toBe(false);
  });
});
