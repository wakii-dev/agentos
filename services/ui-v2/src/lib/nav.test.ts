import { describe, expect, it } from "vitest";
import { NAV_ITEMS, TEACH_PATH, navLabel } from "@/lib/nav";

describe("navLabel (TD-0530)", () => {
  it("đọc nhãn từ NAV_ITEMS — tab Dạy việc", () => {
    expect(navLabel(TEACH_PATH)).toBe("Dạy việc");
    expect(NAV_ITEMS.some((i) => i.to === TEACH_PATH)).toBe(true);
  });

  it("route không có trong nav ⇒ ném lỗi, không trả chuỗi rỗng", () => {
    expect(() => navLabel("/no-such-tab")).toThrow(/no-such-tab/);
  });
});

describe("thứ tự NAV_ITEMS (R-10, kb-faq-admin-restore)", () => {
  const order = NAV_ITEMS.map((i) => i.to);

  it("Quản trị kho văn bản đứng ngay sau Hỏi đáp quy định (vị trí 3)", () => {
    expect(order.indexOf("/kb-chat")).toBe(1);
    expect(order.indexOf("/kb-admin")).toBe(2);
    expect(NAV_ITEMS[2].capability).toBe("kb.admin");
  });

  it("các mục còn lại giữ nguyên thứ tự tương đối, danh sách vẫn phẳng", () => {
    expect(order.filter((to) => to !== "/kb-admin")).toEqual([
      "/overview", "/kb-chat", "/workflows", "/workflows/new", "/sessions", "/runs", "/approvals",
      "/tasks", "/workforce", "/devices", "/templates", "/insights", "/audit", "/content-safety",
      "/skill-type-proposals", "/admin/users", "/settings",
    ]);
    expect(new Set(order).size).toBe(order.length);
  });
});
