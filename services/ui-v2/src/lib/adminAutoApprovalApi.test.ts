import { beforeEach, describe, expect, it, vi } from "vitest";
import { adminAutoApprovalApi } from "@/lib/adminAutoApprovalApi";
import { call } from "@/lib/http";

vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: vi.fn() };
});

describe("adminAutoApprovalApi — đường gọi typed client", () => {
  beforeEach(() => vi.clearAllMocks());

  it("steps() đọc danh mục bước duyệt", async () => {
    vi.mocked(call).mockResolvedValueOnce({ workers: [] });
    expect(await adminAutoApprovalApi.steps()).toEqual({ workers: [] });
    expect(vi.mocked(call)).toHaveBeenCalledWith("/admin/auto-approval/steps");
  });

  it("setStep() PUT đúng flow/bước (mã hoá URL) với thân snake_case", async () => {
    vi.mocked(call).mockResolvedValueOnce({ step_id: "s03" });
    const body = { tenants: ["long_chau"], mode: "inherit_parent" as const, fallback: "require" as const,
      confirm_own_pat: false };
    await adminAutoApprovalApi.setStep("wf a/b", "s03", body);
    expect(vi.mocked(call)).toHaveBeenCalledWith("/admin/auto-approval/steps/wf%20a%2Fb/s03",
      { method: "PUT", body });
  });

  it("log() gửi kind + bộ lọc + cursor, bỏ ô rỗng", async () => {
    vi.mocked(call).mockResolvedValue({ items: [], next_cursor: null, has_more: false });
    await adminAutoApprovalApi.log("changes", { flow_key: "wf_x", tenant_id: "", date_from: "2026-11-01" });
    expect(vi.mocked(call)).toHaveBeenLastCalledWith(
      "/admin/auto-approval/log?kind=changes&flow_key=wf_x&date_from=2026-11-01");
    await adminAutoApprovalApi.log("decisions", {}, "abc");
    expect(vi.mocked(call)).toHaveBeenLastCalledWith("/admin/auto-approval/log?kind=decisions&cursor=abc");
  });
});
