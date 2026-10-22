/**
 * Khung "chưa có quyền" (spec v3-identity-access-layer R-5 / D-6) + cổng route ở AppShell.
 *
 * Chốt (đỏ khi gỡ bản sửa):
 *   • người dùng có tenant, `capabilities` = quyền nền `tenant.member`
 *     (`kb.read`, `intent.route`, `intent.confirm`) vào thẳng `/kb-admin` hoặc
 *     `/admin/rbac` ⇒ thấy khung, KHÔNG render màn (không bắn API rồi 403);
 *   • màn không đòi quyền (`/kb-chat`) vẫn render bình thường;
 *   • `capabilities` chưa biết/rỗng ⇒ fail-open như nav (render màn, backend quyết);
 *   • đang tải `/auth/me` ⇒ chưa render màn trên route có cổng.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/AppShell";
import { NoPermission } from "@/components/NoPermission";
import { NO_PERMISSION_MESSAGE } from "@/lib/http";

const MEMBER_CAPS = ["kb.read", "intent.route", "intent.confirm"];

const capState = vi.hoisted(() => ({
  caps: [] as string[] | null,
  loading: false,
}));

vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => {
    const known = Array.isArray(capState.caps) && capState.caps.length > 0;
    return {
      can: (p: string) => (known ? capState.caps!.includes(p) : true),
      resolved: known,
      loading: capState.loading,
    };
  },
  useCapability: () => ({ allowed: true, resolved: false, loading: false }),
}));

vi.mock("@/lib/api", () => ({
  api: { currentUser: () => ({ username: "member.user", name: "Member" }), logout: vi.fn() },
}));

function renderShellAt(pathname: string) {
  render(
    <MemoryRouter initialEntries={[pathname]}>
      <Routes>
        <Route path="*" element={<AppShell><div data-testid="page-body">noi-dung</div></AppShell>} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => {
  capState.caps = [];
  capState.loading = false;
});

describe("NoPermission", () => {
  it("hiện câu chung, role=alert, mã quyền cần có", () => {
    render(<MemoryRouter><NoPermission capability="kb.admin" /></MemoryRouter>);
    const frame = screen.getByTestId("no-permission");
    expect(frame.getAttribute("role")).toBe("alert");
    expect(screen.getByTestId("no-permission-message").textContent).toContain(NO_PERMISSION_MESSAGE);
    expect(NO_PERMISSION_MESSAGE).toBe("Tài khoản chưa có quyền dùng chức năng này — liên hệ quản trị");
    expect(screen.getByTestId("no-permission-capability").textContent).toContain("kb.admin");
  });

  it("CTA điều hướng nội bộ về Giới thiệu chung (router, không window.location)", () => {
    render(
      <MemoryRouter initialEntries={["/kb-admin"]}>
        <Routes>
          <Route path="/kb-admin" element={<NoPermission />} />
          <Route path="/overview" element={<div data-testid="overview">overview</div>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.queryByTestId("no-permission-capability")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Giới thiệu chung/ }));
    expect(screen.getByTestId("overview")).toBeTruthy();
  });
});

describe("AppShell — cổng route theo capability", () => {
  it.each([
    ["/kb-admin", "kb.admin"],
    ["/admin/rbac", "rbac.admin"],
    ["/admin/tenants", "tenants.admin"],
    ["/workforce/w-1", "workers.read"],
  ])("thành viên vào thẳng %s ⇒ khung chưa có quyền (%s), không render màn", (path, cap) => {
    capState.caps = MEMBER_CAPS;
    renderShellAt(path);
    expect(screen.getByTestId("no-permission")).toBeTruthy();
    expect(screen.getByTestId("no-permission-capability").textContent).toContain(cap);
    expect(screen.queryByTestId("page-body")).toBeNull();
  });

  it("thành viên vào /kb-chat (không đòi quyền) ⇒ render màn", () => {
    capState.caps = MEMBER_CAPS;
    renderShellAt("/kb-chat");
    expect(screen.getByTestId("page-body")).toBeTruthy();
    expect(screen.queryByTestId("no-permission")).toBeNull();
  });

  it("có đúng quyền ⇒ render màn", () => {
    capState.caps = [...MEMBER_CAPS, "kb.admin"];
    renderShellAt("/kb-admin");
    expect(screen.getByTestId("page-body")).toBeTruthy();
  });

  it("capabilities chưa biết ⇒ fail-open (backend vẫn là cổng thật)", () => {
    capState.caps = null;
    renderShellAt("/admin/rbac");
    expect(screen.getByTestId("page-body")).toBeTruthy();
  });

  it("đang tải /auth/me trên route có cổng ⇒ chưa render màn, chưa báo thiếu quyền", () => {
    capState.caps = null;
    capState.loading = true;
    renderShellAt("/kb-admin");
    expect(screen.queryByTestId("page-body")).toBeNull();
    expect(screen.queryByTestId("no-permission")).toBeNull();
    expect(screen.getByRole("status")).toBeTruthy();
  });
});
