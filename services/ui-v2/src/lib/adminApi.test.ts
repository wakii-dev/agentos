/**
 * Test hợp đồng của tầng typed API quản trị: đúng path, đúng method/body, bóc
 * đúng envelope. Đây là **biên** với `services/api` nên test này canh chính xác
 * những gì backend trả về (xem `docs/_handoff/v3-v2-parity-fe-admin-done.md` §2).
 *
 * Chỉ `call` bị stub; `qs` + `ApiError` giữ bản thật để path query và nhánh lỗi
 * được kiểm đúng như lúc chạy.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { call, ApiError } from "@/lib/http";
import {
  adminApi, adminErrorCode, adminErrorMessage, flagDescription, flagLabel, meApi, sourceLabel, statusLabel,
  type TenantFlag,
} from "@/lib/adminApi";

vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: vi.fn() };
});

const mockCall = vi.mocked(call);

beforeEach(() => {
  vi.clearAllMocks();
  mockCall.mockResolvedValue({} as never);
});

describe("adminApi — người dùng", () => {
  it("liệt kê không tham số và có tìm kiếm", async () => {
    mockCall.mockResolvedValue([] as never);
    await adminApi.listUsers();
    expect(mockCall).toHaveBeenLastCalledWith("/admin/users");
    await adminApi.listUsers("finance lead");
    expect(mockCall).toHaveBeenLastCalledWith("/admin/users?search=finance+lead");
  });

  it("GET /admin/users trả MẢNG THUẦN (không envelope) — trả nguyên mảng", async () => {
    mockCall.mockResolvedValue([{ id: "u1", username: "a", roles: [] }] as never);
    const users = await adminApi.listUsers();
    expect(users).toHaveLength(1);
    expect(users[0].id).toBe("u1");
  });

  it("gán vai trò gửi TOÀN BỘ tập mong muốn bằng PUT", async () => {
    await adminApi.setUserRoles("u 1", ["platform.admin", "hr.lead"]);
    expect(mockCall).toHaveBeenCalledWith("/admin/users/u%201/roles", {
      method: "PUT",
      body: { roles: ["platform.admin", "hr.lead"] },
    });
  });

  it("bật/tắt tài khoản là PUT enabled (xoá mềm)", async () => {
    await adminApi.setUserEnabled("u1", false);
    expect(mockCall).toHaveBeenCalledWith("/admin/users/u1/enabled", { method: "PUT", body: { enabled: false } });
  });

  it("tạo người dùng là POST", async () => {
    await adminApi.createUser({ username: "x", email: "x@local", chain: "fptshop", roles: [] });
    expect(mockCall).toHaveBeenCalledWith("/admin/users", {
      method: "POST",
      body: { username: "x", email: "x@local", chain: "fptshop", roles: [] },
    });
  });

  it("danh mục vai trò bóc {roles} và chịu được body thiếu field", async () => {
    mockCall.mockResolvedValue({ roles: ["a", "b"], count: 2 } as never);
    expect(await adminApi.listRoles()).toEqual(["a", "b"]);
    mockCall.mockResolvedValue({} as never);
    expect(await adminApi.listRoles()).toEqual([]);
  });
});

describe("adminApi — RBAC, ngưỡng duyệt", () => {
  it("bóc {permissions}", async () => {
    mockCall.mockResolvedValue({ permissions: [{ permission_key: "rbac.admin" }], count: 1 } as never);
    const perms = await adminApi.listRbacPermissions();
    expect(perms[0].permission_key).toBe("rbac.admin");
    expect(mockCall).toHaveBeenCalledWith("/admin/rbac-permissions");
  });

  it("lưu một permission bằng PUT và encode key", async () => {
    await adminApi.setRbacPermission("datasets.raw_read", ["platform.admin"]);
    expect(mockCall).toHaveBeenCalledWith("/admin/rbac-permissions/datasets.raw_read", {
      method: "PUT",
      body: { roles: ["platform.admin"] },
    });
  });

  it("ngưỡng duyệt: GET trả object, POST gửi 3 số", async () => {
    await adminApi.getApprovalPolicy();
    expect(mockCall).toHaveBeenLastCalledWith("/admin/policies");
    await adminApi.setApprovalPolicy({ auto_approve_below: 1, escalation_threshold: 2, max_approvers: 3 });
    expect(mockCall).toHaveBeenLastCalledWith("/admin/policies", {
      method: "POST",
      body: { auto_approve_below: 1, escalation_threshold: 2, max_approvers: 3 },
    });
  });
});

describe("adminApi — chuỗi, phòng ban, lĩnh vực", () => {
  it("chuỗi: public vs admin, tạo, sửa", async () => {
    mockCall.mockResolvedValue({ tenants: [{ slug: "frt" }], count: 1 } as never);
    expect(await adminApi.listTenants()).toHaveLength(1);
    expect(mockCall).toHaveBeenLastCalledWith("/tenants");
    await adminApi.adminListTenants();
    expect(mockCall).toHaveBeenLastCalledWith("/admin/tenants");
    await adminApi.createTenant({ slug: "lc", display_name: "LC" });
    expect(mockCall).toHaveBeenLastCalledWith("/admin/tenants", { method: "POST", body: { slug: "lc", display_name: "LC" } });
    await adminApi.updateTenant("long_chau", { status: "inactive" });
    expect(mockCall).toHaveBeenLastCalledWith("/admin/tenants/long_chau", { method: "PUT", body: { status: "inactive" } });
  });

  it("phòng ban: bóc {departments} + create/update", async () => {
    mockCall.mockResolvedValue({ departments: [{ slug: "tax" }], count: 1 } as never);
    expect(await adminApi.adminListDepartments()).toHaveLength(1);
    expect(mockCall).toHaveBeenLastCalledWith("/admin/departments");
    await adminApi.createDepartment({ slug: "tax", name: "Thuế" });
    expect(mockCall).toHaveBeenLastCalledWith("/admin/departments", { method: "POST", body: { slug: "tax", name: "Thuế" } });
    await adminApi.updateDepartment("tax", { enabled: false });
    expect(mockCall).toHaveBeenLastCalledWith("/admin/departments/tax", { method: "PUT", body: { enabled: false } });
  });

  it("lĩnh vực: bóc {domains} + create/update", async () => {
    mockCall.mockResolvedValue({ domains: [{ slug: "finance" }], count: 1 } as never);
    expect(await adminApi.adminListDomains()).toHaveLength(1);
    expect(mockCall).toHaveBeenLastCalledWith("/admin/domains");
    await adminApi.updateDomain("finance", { status: "inactive" });
    expect(mockCall).toHaveBeenLastCalledWith("/admin/domains/finance", { method: "PUT", body: { status: "inactive" } });
  });

  it("NIST: GET giữ nguyên envelope; PUT normalize về profile (vertical fallback)", async () => {
    mockCall.mockResolvedValue({ vertical: "finance", profile: { version: 2 }, history: [] } as never);
    const res = await adminApi.getNist("finance");
    expect(res.vertical).toBe("finance");
    expect(mockCall).toHaveBeenLastCalledWith("/admin/domains/finance/nist");

    // PUT trả {vertical, profile} — profile có thể KHÔNG mang `vertical`.
    mockCall.mockResolvedValue({ vertical: "finance", profile: { version: 3 } } as never);
    const profile = await adminApi.updateNist("finance", { delegation_max: "L3" });
    expect(profile.version).toBe(3);
    expect(profile.vertical).toBe("finance");
  });

  it("redaction: GET bóc {policies}; PUT trả r.policy", async () => {
    mockCall.mockResolvedValue({ domain: "finance", policies: [{ feature: "intake" }], count: 1 } as never);
    expect(await adminApi.listRedaction("finance")).toHaveLength(1);
    mockCall.mockResolvedValue({ domain: "finance", policy: { feature: "intake", version: 2 } } as never);
    const policy = await adminApi.updateRedaction("finance", { feature: "intake", mask_identity: true });
    expect(policy.version).toBe(2);
    expect(mockCall).toHaveBeenLastCalledWith("/admin/domains/finance/redaction", {
      method: "PUT",
      body: { feature: "intake", mask_identity: true },
    });
  });

  it("ràng buộc tenant↔domain: tenant_id trên query, upsert bằng PUT", async () => {
    mockCall.mockResolvedValue({ tenant_id: "fptshop", bindings: [], count: 0 } as never);
    expect(await adminApi.listTenantDomains("fptshop")).toEqual([]);
    expect(mockCall).toHaveBeenLastCalledWith("/admin/tenant-domains?tenant_id=fptshop");
    await adminApi.setTenantDomain("fptshop", "finance", true);
    expect(mockCall).toHaveBeenLastCalledWith("/admin/tenant-domains", {
      method: "PUT",
      body: { tenant_id: "fptshop", domain_id: "finance", enabled: true },
    });
  });
});

describe("adminApi — cờ tính năng + /me", () => {
  it("cờ: tenant_id bắt buộc trên query; PUT gửi flag_key", async () => {
    mockCall.mockResolvedValue({ tenant_id: "fptshop", flags: [{ key: "redaction.enabled" }] } as never);
    expect(await adminApi.listTenantFlags("fptshop")).toHaveLength(1);
    expect(mockCall).toHaveBeenLastCalledWith("/admin/tenant-flags?tenant_id=fptshop");
    await adminApi.setTenantFlag("fptshop", "redaction.enabled", false);
    expect(mockCall).toHaveBeenLastCalledWith("/admin/tenant-flags", {
      method: "PUT",
      body: { tenant_id: "fptshop", flag_key: "redaction.enabled", enabled: false },
    });
  });

  it("/me: kênh thông báo gửi đủ 4 boolean (contract StrictBool)", async () => {
    await meApi.getNotificationChannels();
    expect(mockCall).toHaveBeenLastCalledWith("/me/notifications/channels");
    await meApi.setNotificationChannels({ in_app: true, email: false, teams: false, zalo: false });
    expect(mockCall).toHaveBeenLastCalledWith("/me/notifications/channels", {
      method: "PUT",
      body: { in_app: true, email: false, teams: false, zalo: false },
    });
    await meApi.getIdentity();
    expect(mockCall).toHaveBeenLastCalledWith("/me/identity");
  });
});

describe("nhãn tiếng Việt", () => {
  const flag = (key: string, label: string): TenantFlag => ({
    key, label, description: "", enabled: false, source: "default", risk: null, security_sensitive: false,
  });

  it("cờ đã biết dùng nhãn VN; cờ lạ rơi về label rồi key", () => {
    expect(flagLabel(flag("redaction.enabled", "admin.flags.redaction_enabled"))).toBe("Bật che PII");
    expect(flagLabel(flag("x.unknown", "admin.flags.x"))).toBe("admin.flags.x");
    expect(flagLabel({ ...flag("x.unknown", ""), label: "" })).toBe("x.unknown");
  });

  it("cờ tự duyệt gửi biểu mẫu (R-13) có nhãn + mô tả VN, không lộ i18n key", () => {
    const f = {
      ...flag("devices.standing_approval_enabled", "admin.flags.devices_standing_approval_enabled"),
      description: "admin.flags.devices_standing_approval_enabled.desc",
    };
    expect(flagLabel(f)).toBe("Cho phép tự duyệt gửi biểu mẫu trên máy");
    expect(flagDescription(f)).toMatch(/Tắt cờ thì mọi lần gửi biểu mẫu trên máy đều dừng hỏi lại/);
    expect(flagDescription(flag("x.unknown", "admin.flags.x"))).toBeNull();
  });

  it("cờ tự sinh FAQ (#3194) có nhãn + mô tả VN, không lộ i18n key", () => {
    const f = { ...flag("kb.faq_autogen", "admin.flags.kb_faq_autogen"), description: "admin.flags.kb_faq_autogen.desc" };
    expect(flagLabel(f)).toBe("Tự sinh FAQ khi tải văn bản lên");
    expect(flagDescription(f)).toMatch(/FAQ chỉ do quy trình biên soạn \(hybrid\) tạo/);
  });

  it("nguồn + trạng thái có nhãn VN, giá trị lạ hiện nguyên văn", () => {
    expect(sourceLabel("tenant")).toBe("Riêng tenant");
    expect(sourceLabel("open_all")).toBe("Mọi vai trò");
    expect(sourceLabel("weird")).toBe("weird");
    expect(statusLabel("active")).toBe("Đang dùng");
    expect(statusLabel(null)).toBe("—");
  });
});

describe("adminErrorMessage", () => {
  it("ưu tiên chữ của backend (detail + resolution)", () => {
    const err = new ApiError(409, "Conflict", JSON.stringify({
      code: "SELF_LOCKOUT",
      detail: "Không thể xóa vai trò platform.admin của chính mình.",
      resolution: { detail: "Nhờ một admin khác thay đổi vai trò của bạn nếu cần." },
    }));
    expect(adminErrorMessage(err)).toBe(
      "Không thể xóa vai trò platform.admin của chính mình. Nhờ một admin khác thay đổi vai trò của bạn nếu cần.",
    );
    expect(adminErrorCode(err)).toBe("SELF_LOCKOUT");
  });

  it("detail dạng MẢNG (RequestValidationError của FastAPI) không bị render thô", () => {
    const err = new ApiError(422, "Unprocessable", JSON.stringify({ detail: [{ loc: ["body"], msg: "field required" }] }));
    const msg = adminErrorMessage(err);
    expect(msg).toBe("Dữ liệu chưa hợp lệ — kiểm tra lại các trường rồi thử lại.");
    expect(msg).not.toContain("object");
  });

  it("403 nói rõ thiếu quyền; body không phải JSON vẫn có thông điệp theo status", () => {
    expect(adminErrorMessage(new ApiError(403, "Forbidden", "nope"))).toContain("chưa được cấp quyền");
    expect(adminErrorMessage(new ApiError(503, "Unavailable", ""))).toContain("không khả dụng");
  });

  it("lỗi không phải ApiError dùng câu dự phòng", () => {
    expect(adminErrorMessage(new Error("boom"), "Không lưu được.")).toBe("Không lưu được.");
    expect(adminErrorCode(new Error("boom"))).toBeNull();
  });
});
