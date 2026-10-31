import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MyPermissionsCard } from "@/components/kb/MyPermissionsCard";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { setLocale } from "@/lib/i18n";

vi.mock("@/lib/kbLifecycleApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/kbLifecycleApi")>();
  return { ...actual, kbLifecycleApi: { ...actual.kbLifecycleApi, myPermissions: vi.fn() } };
});

afterEach(async () => { await setLocale("vi"); });

describe("MyPermissionsCard — ghi chú quyền do FE dịch (#1673)", () => {
  it("EN: hiện ghi chú tiếng Anh, KHÔNG in nguyên chuỗi tiếng Việt cố định của máy chủ", async () => {
    vi.mocked(kbLifecycleApi.myPermissions).mockResolvedValue({
      source: "groups", departments: [], admin_read_only: false,
      notice: "Quyền Nhân viên soạn / Trưởng bộ phận do SSO/IAM cấp cho tài khoản của anh chị.",
    } as never);
    await setLocale("en");
    render(<QueryClientProvider client={new QueryClient()}><MyPermissionsCard /></QueryClientProvider>);
    expect(await screen.findByText(/granted to your account by SSO\/IAM/)).toBeTruthy();
    expect(screen.queryByText(/Quyền Nhân viên soạn/)).toBeNull();
  });
});
