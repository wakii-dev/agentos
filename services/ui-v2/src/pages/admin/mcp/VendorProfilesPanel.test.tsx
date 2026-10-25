/**
 * "Kết nối hệ thống" → Hồ sơ hãng ngoài (spec mcp-external-gateway T-8 · R-13).
 *
 * Khoá: sửa hồ sơ gửi đúng JSON đã sửa + lý do; JSON hỏng ⇒ không gửi; ngưng cần lý do;
 * câu từ chối của backend (JSON Schema / luật) hiện cho quản trị.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { vendorOAuthApi, type VendorProfileRow } from "@/lib/vendorOAuthApi";
import { VendorProfilesPanel } from "./VendorProfilesPanel";

vi.mock("@/lib/vendorOAuthApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/vendorOAuthApi")>();
  return { ...actual, vendorOAuthApi: { profiles: vi.fn(), versions: vi.fn(), putProfile: vi.fn(), retire: vi.fn(), restore: vi.fn() } };
});
const api = vi.mocked(vendorOAuthApi);

const ROW: VendorProfileRow = {
  server_key: "acme-social", kind: "vendor_rest",
  profile: { server_key: "acme-social", kind: "vendor_rest", display_name: "Acme Social" },
  profile_hash: "h1", version: 3, status: "active", source: "seed", updated_by: "seed",
  created_at: "2026-10-25T00:00:00Z", updated_at: "2026-10-25T00:00:00Z", retired_at: null, retired_by: null,
};

function wrap() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><VendorProfilesPanel /></QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  api.profiles.mockResolvedValue({ kinds: ["vendor_rest", "vendor_mcp"], statuses: ["active", "retired"], items: [ROW] });
});

describe("vendor profiles admin", () => {
  it("saves the edited JSON with a reason", async () => {
    api.putProfile.mockResolvedValue({ ...ROW, version: 4, changed: true });
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: "Sửa hồ sơ acme-social" }));
    const box = screen.getByLabelText("Hồ sơ (JSON)") as HTMLTextAreaElement;
    const edited = { ...ROW.profile, display_name: "Acme 2" };
    fireEvent.change(box, { target: { value: JSON.stringify(edited) } });
    fireEvent.change(screen.getByLabelText("Lý do (ghi vào nhật ký kiểm toán)"), { target: { value: "đổi tên hiển thị" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu hồ sơ" }));
    await waitFor(() => expect(api.putProfile).toHaveBeenCalledWith("acme-social", edited, "đổi tên hiển thị"));
    expect(await screen.findByText("Đã lưu hồ sơ acme-social (phiên bản 4).")).toBeTruthy();
  });

  it("broken JSON is never sent and the backend refusal is shown", async () => {
    api.putProfile.mockRejectedValue(new ApiError(422, "Unprocessable Entity", JSON.stringify({ detail: "Profile không được chứa thông tin bí mật (tại auth)" })));
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: "Sửa hồ sơ acme-social" }));
    const box = screen.getByLabelText("Hồ sơ (JSON)");
    fireEvent.change(screen.getByLabelText("Lý do (ghi vào nhật ký kiểm toán)"), { target: { value: "thử sửa hồ sơ" } });
    fireEvent.change(box, { target: { value: "{ not json" } });
    expect((screen.getByRole("button", { name: "Lưu hồ sơ" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(box, { target: { value: JSON.stringify(ROW.profile) } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu hồ sơ" }));
    await waitFor(() => expect(api.putProfile).toHaveBeenCalledTimes(1));
    expect(await screen.findByRole("alert")).toBeTruthy();
  });

  it("retiring needs a reason", async () => {
    api.retire.mockResolvedValue({ ...ROW, status: "retired" });
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: "Ngưng hồ sơ acme-social" }));
    const confirm = screen.getByRole("button", { name: "Xác nhận ngưng" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Lý do (ghi vào nhật ký kiểm toán)"), { target: { value: "hãng ngừng hợp tác" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(api.retire).toHaveBeenCalledWith("acme-social", "hãng ngừng hợp tác"));
  });
});
