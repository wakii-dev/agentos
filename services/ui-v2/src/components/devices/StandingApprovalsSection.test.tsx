/**
 * Khu "Tự duyệt gửi biểu mẫu" trên trang Thiết bị (spec mcp-enablement R-13):
 *
 *  • danh sách hiện quy trình, bước, máy, ngày tạo/dùng, trạng thái bằng tiếng Việt;
 *  • Thu hồi = POST lý do (≥5 ký tự, nút tắt khi ngắn hơn);
 *  • "Cả pháp nhân" (scope=tenant) CHỈ có với `devices.manage`;
 *  • cờ tenant tắt ⇒ nói rõ tự duyệt đang không được áp.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StandingApprovalsSection } from "@/components/devices/StandingApprovalsSection";
import { deviceWriteApi, type DeviceStandingApproval } from "@/lib/deviceWriteApi";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: { me: vi.fn(), isAuthed: () => true, currentUser: () => ({ username: "finance.lead" }) },
}));

vi.mock("@/lib/deviceWriteApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/deviceWriteApi")>();
  return {
    ...actual,
    deviceWriteApi: {
      listConfirmations: vi.fn(), decide: vi.fn(), listStanding: vi.fn(), revokeStanding: vi.fn(),
    },
  };
});

const STANDING: DeviceStandingApproval = {
  standing_id: "dsa_0123abcd",
  workflow_id: "wf_1",
  workflow_name: "Nộp hoá đơn đầu vào",
  step_id: "submit_invoice",
  step_name: "Gửi biểu mẫu kê khai",
  user_sub: "finance.lead",
  device_id: "dev_1",
  device_name: "Laptop công ty",
  status: "active",
  created_from: "dwc_0123abcd",
  created_by: "finance.lead",
  created_at: "2026-10-20T09:00:00Z",
  ended_by: null,
  ended_at: null,
  end_reason: null,
  last_used_at: "2026-10-21T09:00:00Z",
};

function renderSection() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <StandingApprovalsSection />
    </QueryClientProvider>,
  );
}

const asUser = () =>
  vi.mocked(api.me).mockResolvedValue({ username: "finance.lead", capabilities: ["devices.link"] });
const asIt = () =>
  vi.mocked(api.me).mockResolvedValue({ username: "it.admin", capabilities: ["devices.link", "devices.manage"] });

beforeEach(() => {
  asUser();
  vi.mocked(deviceWriteApi.listStanding).mockReset()
    .mockResolvedValue({ items: [STANDING], standing_enabled: true });
  vi.mocked(deviceWriteApi.revokeStanding).mockReset()
    .mockResolvedValue({ ...STANDING, status: "revoked" });
});

describe("Tự duyệt gửi biểu mẫu", () => {
  it("liệt kê quy trình · bước, máy, ngày tạo/dùng và trạng thái tiếng Việt", async () => {
    renderSection();
    const item = (await screen.findByText("Nộp hoá đơn đầu vào · Gửi biểu mẫu kê khai")).closest("li")!;
    expect(within(item).getByText("Đang áp dụng")).toBeTruthy();
    expect(within(item).getByText("Laptop công ty")).toBeTruthy();
    expect(within(item).getByText(/Tạo .* · dùng lần cuối/)).toBeTruthy();
    expect(deviceWriteApi.listStanding).toHaveBeenCalledWith({ status: "active", scope: "mine" });
  });

  it("Thu hồi gửi lý do; nút tắt khi lý do < 5 ký tự", async () => {
    renderSection();
    await userEvent.click(await screen.findByRole("button", { name: /^Thu hồi tự duyệt: Nộp hoá đơn/ }));
    const dialog = await screen.findByRole("dialog");
    const submit = within(dialog).getByRole("button", { name: "Thu hồi" });
    await userEvent.type(within(dialog).getByLabelText("Lý do thu hồi"), "abc");
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    await userEvent.type(within(dialog).getByLabelText("Lý do thu hồi"), " đổi máy");
    expect((submit as HTMLButtonElement).disabled).toBe(false);
    await userEvent.click(submit);
    await waitFor(() =>
      expect(deviceWriteApi.revokeStanding).toHaveBeenCalledWith("dsa_0123abcd", "abc đổi máy"));
  });

  it("người dùng thường không có 'Cả pháp nhân'", async () => {
    renderSection();
    await screen.findByText("Nộp hoá đơn đầu vào · Gửi biểu mẫu kê khai");
    await waitFor(() => expect(api.me).toHaveBeenCalled());
    // Chờ /auth/me trả về (fail-open ⇒ trước đó vẫn hiện).
    await waitFor(() => expect(screen.queryByRole("checkbox", { name: "Cả pháp nhân" })).toBeNull());
  });

  it("devices.manage thấy 'Cả pháp nhân' ⇒ xin scope=tenant", async () => {
    asIt();
    renderSection();
    const toggle = await screen.findByRole("checkbox", { name: "Cả pháp nhân" });
    await userEvent.click(toggle);
    await waitFor(() =>
      expect(deviceWriteApi.listStanding).toHaveBeenCalledWith({ status: "active", scope: "tenant" }));
  });

  it("cờ tenant tắt ⇒ báo tự duyệt đang không được áp dụng", async () => {
    vi.mocked(deviceWriteApi.listStanding).mockResolvedValue({ items: [STANDING], standing_enabled: false });
    renderSection();
    expect(await screen.findByText(/Quản trị viên đã tắt tự duyệt cho pháp nhân/)).toBeTruthy();
  });
});
