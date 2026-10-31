/**
 * Form Đăng ký kết nối — bố cục mobile (#1652). jsdom không có layout nên khẳng định các
 * class chặn min-content của `<select>` hệ thống (tên dài) kéo track grid + control vượt
 * card 358px ở viewport 390px. Đỏ khi gỡ bản sửa: bỏ `grid-cols-1` / `min-w-0` ⇒ đỏ.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CredentialRegisterForm } from "./CredentialRegisterForm";
import type { MyCredentials } from "@/lib/mcpCredentialsApi";

vi.mock("@/lib/mcpCredentialsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/mcpCredentialsApi")>();
  return { ...actual, mcpCredentialsApi: { register: vi.fn() } };
});

const CONSENT = { version: "mcp-owner-consent-v1", text: "Tôi cho phép dùng mã để gọi {server}." };
const DATA: MyCredentials = {
  tenant_id: "fptshop", tenants: ["fptshop"], items: [], max_days: 365, consent: CONSENT,
  servers: [{
    server_key: "jira-confluence", enabled: true, consent: CONSENT,
    display_name: "Hệ thống quản lý công việc và tài liệu nội bộ của toàn bộ khối bán lẻ (tên rất dài)",
  }],
};

describe("CredentialRegisterForm — bố cục mobile (#1652)", () => {
  it("lưới form một cột minmax(0,1fr) trên mobile; ô nhập và select co được", () => {
    const client = new QueryClient();
    render(
      <QueryClientProvider client={client}>
        <CredentialRegisterForm data={DATA} onDone={vi.fn()} />
      </QueryClientProvider>,
    );
    for (const id of ["cred-server", "cred-label", "cred-secret", "cred-expiry"]) {
      const control = document.getElementById(id) as HTMLElement;
      expect(control.parentElement?.className, id).toContain("min-w-0");
    }
    const select = screen.getByLabelText("Hệ thống");
    expect(select.className).toContain("min-w-0");
    expect(select.className).toContain("max-w-full");
    expect(select.parentElement?.parentElement?.className).toContain("grid-cols-1");
  });
});
