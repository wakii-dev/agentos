import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import {
  describeRole, isIdpSystemRole, KNOWN_ROLE_CODES, roleLabel, roleOptionText, setShowRoleCodes, splitRoles,
} from "@/lib/roleLabels";
import { setLocale } from "@/lib/i18n";

const REPO = join(process.cwd(), "..", "..");

afterEach(async () => {
  setShowRoleCodes(false);
  await setLocale("vi");
});

describe("roleLabels — vai trò hiển thị bằng tên, mã tra lại được (#1671)", () => {
  it("vai trò kỹ thuật của Keycloak gom thành nhóm hệ thống (kể cả default-roles-<realm>)", () => {
    for (const code of ["offline_access", "uma_authorization", "default-roles-ain-dev"]) {
      expect(isIdpSystemRole(code)).toBe(true);
      expect(describeRole(code)).toMatchObject({ system: true, label: "Vai trò hệ thống", code });
    }
    expect(isIdpSystemRole("platform.admin")).toBe(false);
  });

  it("splitRoles: nghiệp vụ đổi nhãn giữ thứ tự; hệ thống tách riêng, không lộ tên realm trong nhãn", () => {
    const { business, system } = splitRoles([
      "offline_access", "workflow.publish", "default-roles-ain-dev", "platform.admin", "tenant.member", "finance.tax_lead",
    ]);
    expect(business.map((r) => r.label)).toEqual(["Xuất bản quy trình", "Quản trị nền tảng", "Thành viên pháp nhân", "Trưởng nhóm Thuế"]);
    expect(business.map((r) => r.code)).toEqual(["workflow.publish", "platform.admin", "tenant.member", "finance.tax_lead"]);
    expect(system).toEqual(["offline_access", "default-roles-ain-dev"]);
    expect(business.map((r) => r.label).join(" ")).not.toMatch(/ain-dev|offline_access/);
  });

  it("mã chưa có nhãn ⇒ mã đã làm đẹp, KHÔNG rỗng; chuỗi đã là chữ người đọc giữ nguyên", () => {
    expect(describeRole("finance.new_role")).toMatchObject({ label: "Finance new role", known: false });
    expect(describeRole("Kế toán trưởng").label).toBe("Kế toán trưởng");
    expect(describeRole("").label).toBe("—");
  });

  it("nhãn đổi theo ngôn ngữ; tuỳ chọn <option> kèm mã khi bật Hiện mã", async () => {
    await setLocale("en");
    expect(roleLabel("platform.admin")).toBe("Platform administrator");
    expect(roleOptionText("hr.lead", false)).toBe("HR team lead");
    expect(roleOptionText("hr.lead", true)).toBe("HR team lead (hr.lead)");
  });

  it("MỌI vai trò seed trong repo đều có nhãn (realm Keycloak, VALID_ROLES, domain seed, gói nhân viên số)", () => {
    const realm = JSON.parse(readFileSync(join(REPO, "infra/keycloak/realm-export.json"), "utf8")) as {
      roles: { realm: { name: string }[] };
    };
    const realmRoles = realm.roles.realm.map((r) => r.name).filter((n) => !isIdpSystemRole(n));
    const auth = readFileSync(join(REPO, "services/api/auth.py"), "utf8");
    const block = auth.slice(auth.indexOf("VALID_ROLES: frozenset"), auth.indexOf("}) | IMPLICIT_ROLES"));
    const validRoles = [...block.matchAll(/^\s+"([a-z_.]+)",\s*(?:#.*)?$/gm)].map((m) => m[1]!);

    // Vai trò gán làm owner/approver ở dữ liệu seed — KHÔNG nằm trong VALID_ROLES nhưng vẫn lên UI (Domain, Phê duyệt).
    const ROLE_FIELD = /\b(?:owner_role|default_approver_role|approver_role)\b["']?\s*[:=]\s*["']([a-z][a-z0-9_]*\.[a-z0-9_.]+)["']/g;
    const packsDir = join(REPO, "services/runtime/workforce_seed/packs");
    const seedFiles = [
      join(REPO, "services/runtime/migrations/domains.py"),
      join(REPO, "services/api/routes_runs_cross_domain.py"),
      ...readdirSync(packsDir).filter((f) => f.endsWith(".json")).map((f) => join(packsDir, f)),
    ];
    const seedRoles = seedFiles.flatMap((f) => [...readFileSync(f, "utf8").matchAll(ROLE_FIELD)].map((m) => m[1]!));
    expect(seedRoles).toEqual(expect.arrayContaining(["finance.director", "finance.controller", "finance.lead"]));

    const expected = new Set([...realmRoles, ...validRoles, ...seedRoles, "tenant.member"]);
    expect(expected.size).toBeGreaterThanOrEqual(32);
    const missing = [...expected].filter((code) => !describeRole(code).known);
    expect(missing).toEqual([]);
    // Bảng nhãn không chứa mã không còn tồn tại ở bất kỳ nguồn nào.
    expect(KNOWN_ROLE_CODES.filter((c) => !expected.has(c))).toEqual([]);
  });

  it("tenant.member theo glossary v3: tenant = Pháp nhân / Legal entity (không dùng 'chuỗi')", async () => {
    expect(roleLabel("tenant.member")).toBe("Thành viên pháp nhân");
    await setLocale("en");
    expect(roleLabel("tenant.member")).toBe("Legal entity member");
  });

  it("#1712: vai trò miền <lĩnh vực>.<chức năng> chưa có nhãn riêng được GHÉP, không in mã tiếng Anh giữa giao diện Việt", async () => {
    expect(roleLabel("ecommerce.manager")).toBe("Quản lý Thương mại điện tử");
    expect(roleLabel("ecommerce.leader")).toBe("Trưởng nhóm Thương mại điện tử");
    expect(describeRole("ecommerce.manager").known).toBe(false); // vẫn nằm ngoài bảng nhãn riêng
    await setLocale("en");
    expect(roleLabel("ecommerce.manager")).toBe("E-commerce manager");
    expect(roleLabel("ecommerce.leader")).toBe("E-commerce team lead");
  });

  it("lĩnh vực hoặc chức năng lạ ⇒ không ghép bừa, rơi về mã làm đẹp; nhãn riêng luôn thắng", () => {
    expect(roleLabel("ecommerce.wizard")).toBe("Ecommerce wizard");
    expect(roleLabel("unknowndomain.manager")).toBe("Unknowndomain manager");
    expect(roleLabel("a.b.c")).toBe("A b c");
    expect(roleLabel("finance.director")).toBe("Giám đốc Tài chính"); // nhãn riêng, không bị ghép đè
  });
});
