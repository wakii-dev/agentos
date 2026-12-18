import { describe, expect, it } from "vitest";
import { LIVING_ENTERPRISE_PATH, NAV_ITEMS, TEACH_PATH, capabilityAllowed, fullPageTarget, isFullPagePath, navLabel, safeInternalPath } from "@/lib/nav";

describe("Giá trị & điểm nghẽn (spec insights-ticket-dashboard §Design 1)", () => {
  const gate = NAV_ITEMS.find((i) => i.to === "/insights")?.capability;

  it("hiện khi có insights.view_domain HOẶC metrics.read", () => {
    expect(gate).toEqual(["insights.view_domain", "metrics.read"]);
    expect(capabilityAllowed(gate, (p) => p === "insights.view_domain")).toBe(true);
    expect(capabilityAllowed(gate, (p) => p === "metrics.read")).toBe(true);
    expect(capabilityAllowed(gate, () => false)).toBe(false);
  });
});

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
      "/overview", "/kb-chat", "/workflows", "/work-intake", "/work-intake/mine", "/work-intake/manage", "/workflows/new", "/sessions", "/my-connections", "/runs", "/approvals",
      "/tasks", "/workforce", "/department-staff", "/devices", "/templates", "/insights", "/living-enterprise/", "/audit", "/content-safety",
      "/skill-type-proposals", "/admin/users", "/settings",
    ]);
    expect(new Set(order).size).toBe(order.length);
  });
});

describe("Kết nối của tôi (mcp-enabler T-7)", () => {
  it("đứng ngay sau Phiên đăng nhập và có cổng mcp.credential.manage", () => {
    const order = NAV_ITEMS.map((i) => i.to);
    expect(order.indexOf("/my-connections")).toBe(order.indexOf("/sessions") + 1);
    expect(NAV_ITEMS.find((i) => i.to === "/my-connections")?.capability).toBe("mcp.credential.manage");
  });
});

describe("Văn phòng số (spec living-enterprise R-33)", () => {
  const item = NAV_ITEMS.find((i) => i.to === LIVING_ENTERPRISE_PATH);

  it("một mục, đứng sau Giá trị & điểm nghẽn, ai đăng nhập cũng thấy, mở cả trang", () => {
    expect(LIVING_ENTERPRISE_PATH).toBe("/living-enterprise/");
    expect(item?.label).toBe("Văn phòng số");
    expect(item?.capability).toBeUndefined();
    expect(item?.fullPage).toBe(true);
    const order = NAV_ITEMS.map((i) => i.to);
    expect(order.indexOf(LIVING_ENTERPRISE_PATH)).toBe(order.indexOf("/insights") + 1);
    expect(NAV_ITEMS.filter((i) => i.fullPage)).toHaveLength(1);
  });

  it("fullPageTarget nhận path của app riêng, giữ query/hash", () => {
    expect(fullPageTarget("/living-enterprise/")).toBe("/living-enterprise/");
    expect(fullPageTarget("/living-enterprise")).toBe("/living-enterprise");
    expect(fullPageTarget("/living-enterprise/office?a=1#k")).toBe("/living-enterprise/office?a=1#k");
    expect(isFullPagePath("/living-enterprise/economy")).toBe(true);
  });

  it.each([
    "https://evil.example", "//evil.example", "/\\evil", "javascript:alert(1)", "/living-enterprise-fake",
    "/living-enterprise-fake/office", "\\\\evil.example", "/\t/evil.example", "evil.example/living-enterprise/",
    "", "/workflows", "https://evil.example/living-enterprise/",
  ])("fullPageTarget từ chối %j (không open-redirect, không phải app riêng)", (next) => {
    expect(fullPageTarget(next)).toBeNull();
    expect(isFullPagePath(next)).toBe(false);
  });

  it("safeInternalPath: path nội bộ giữ nguyên, còn lại null", () => {
    expect(safeInternalPath("/runs/7?x=1")).toBe("/runs/7?x=1");
    for (const bad of ["https://evil.example", "//evil.example", "/\\evil", "javascript:alert(1)", "/\n/evil", null, ""]) {
      expect(safeInternalPath(bad)).toBeNull();
    }
  });
});

describe("Nhân sự của phòng (cross-tenant-staff R-2)", () => {
  it("đứng ngay sau Nhân viên số và chỉ hiện với people.cross_tenant.manage", () => {
    const order = NAV_ITEMS.map((i) => i.to);
    expect(order.indexOf("/department-staff")).toBe(order.indexOf("/workforce") + 1);
    expect(NAV_ITEMS.find((i) => i.to === "/department-staff")?.capability).toBe("people.cross_tenant.manage");
  });
});
