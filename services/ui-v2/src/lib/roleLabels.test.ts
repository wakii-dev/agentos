import { afterEach, describe, expect, it } from "vitest";
import { displayRoles, isIdpSystemRole, roleLabel } from "@/lib/roleLabels";
import { setLocale } from "@/lib/i18n";

afterEach(async () => { await setLocale("vi"); });

describe("roleLabels — vai trò hiển thị ở Cài đặt (#1671)", () => {
  it("ẩn vai trò kỹ thuật của Keycloak (kể cả default-roles-<realm>)", () => {
    expect(isIdpSystemRole("offline_access")).toBe(true);
    expect(isIdpSystemRole("uma_authorization")).toBe(true);
    expect(isIdpSystemRole("default-roles-ain-dev")).toBe(true);
    expect(isIdpSystemRole("platform.admin")).toBe(false);
  });

  it("giữ vai trò nghiệp vụ, đổi nhãn khi có, nguyên khoá khi chưa có nhãn", () => {
    const out = displayRoles([
      "offline_access", "uma_authorization", "default-roles-ain-dev",
      "workflow.publish", "platform.admin", "tenant.member", "finance.tax_lead",
    ]);
    expect(out).toEqual(["Xuất bản quy trình", "Quản trị nền tảng", "Thành viên chuỗi", "finance.tax_lead"]);
    expect(out.join(" ")).not.toMatch(/ain-dev|offline_access|uma_authorization/);
  });

  it("danh sách rỗng / null ⇒ rỗng", () => {
    expect(displayRoles(null)).toEqual([]);
    expect(displayRoles([])).toEqual([]);
  });

  it("nhãn đổi theo ngôn ngữ", async () => {
    await setLocale("en");
    expect(roleLabel("platform.admin")).toBe("Platform administrator");
  });
});
