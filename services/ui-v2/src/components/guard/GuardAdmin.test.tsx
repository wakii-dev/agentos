import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { GuardStatsCards } from "@/components/guard/GuardStatsCards";
import { GuardPolicyEditor } from "@/components/guard/GuardPolicyEditor";
import { GuardEventsTable } from "@/components/guard/GuardEventsTable";
import { GuardAdminPage } from "@/pages/GuardAdmin";
import { guardApi } from "@/lib/guardApi";
import type { GuardEventsResponse, GuardPolicy, GuardStats } from "@/lib/guardTypes";

// Keep the real label maps + error parsers; stub only the network methods.
vi.mock("@/lib/guardApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/guardApi")>();
  return {
    ...actual,
    guardApi: { getPolicy: vi.fn(), patchPolicy: vi.fn(), listEvents: vi.fn(), getStats: vi.fn() },
  };
});

const POLICY: GuardPolicy = {
  surface: "*", tenant_id: null, version: 1, source: "default",
  categories: {
    politics: { action: "block", describe: "chinh tri, chu quyen" },
    self_harm: { action: "escalate", describe: "tu hai" },
  },
  allow_examples: ["che do thai san"], fail_closed: true, support_contact: "AIX",
  known_categories: ["politics", "self_harm"],
};

const STATS: GuardStats = {
  days: 7, total: 3,
  by: [
    { direction: "input", category: "politics", action: "block", count: 2 },
    { direction: "output", category: "sexual", action: "block", count: 1 },
  ],
};

const EVENTS: GuardEventsResponse = {
  events: [
    { id: 9, surface: "kb", direction: "input", category: "politics", action: "block",
      source: "model", text_redacted: "«NAME_0» hoi chuyen chinh tri", model: "gemma4:e4b",
      latency_ms: 120, turn_id: "t-9", policy_version: 1, created_at: "2026-10-10T09:00:00Z" },
  ],
  next_cursor: "9",
};

function renderWithClient(node: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(guardApi.getStats).mockResolvedValue(STATS);
  vi.mocked(guardApi.getPolicy).mockResolvedValue(POLICY);
  vi.mocked(guardApi.listEvents).mockResolvedValue(EVENTS);
});

describe("GuardStatsCards", () => {
  it("hiện tổng + đếm theo nhóm/hướng/hành động", async () => {
    renderWithClient(<GuardStatsCards />);
    expect(await screen.findByText("Tổng quyết định")).toBeTruthy();
    // Chặn đầu vào = 2 (politics/input/block), chặn đầu ra = 1.
    expect(screen.getByText("Chặn đầu vào")).toBeTruthy();
    const table = screen.getByRole("table");
    expect(table.textContent).toContain("Chính trị / chủ quyền");
    expect(table.textContent).toContain("Tình dục / 18+");
  });

  it("đổi khoảng thời gian gọi lại API với số ngày mới", async () => {
    renderWithClient(<GuardStatsCards />);
    await screen.findByText("Tổng quyết định");
    fireEvent.change(screen.getByLabelText("Khoảng thời gian thống kê"), { target: { value: "30" } });
    await waitFor(() => expect(guardApi.getStats).toHaveBeenCalledWith(30));
  });
});

describe("GuardPolicyEditor", () => {
  it("render từng nhóm từ chính sách + nhãn nguồn mặc định", async () => {
    renderWithClient(<GuardPolicyEditor />);
    expect(await screen.findByText("Chính trị / chủ quyền")).toBeTruthy();
    expect(screen.getByText("Mặc định nền tảng")).toBeTruthy();
    const sel = screen.getByLabelText("Hành động cho Chính trị / chủ quyền") as HTMLSelectElement;
    expect(sel.value).toBe("block");
  });

  it("đổi hành động rồi lưu gọi patchPolicy với base_version=0 (đang ở mặc định)", async () => {
    vi.mocked(guardApi.patchPolicy).mockResolvedValue({ ...POLICY, source: "tenant", version: 1,
      categories: { ...POLICY.categories, politics: { action: "allow", describe: "chinh tri, chu quyen" } } });
    renderWithClient(<GuardPolicyEditor />);
    const sel = await screen.findByLabelText("Hành động cho Chính trị / chủ quyền");
    fireEvent.change(sel, { target: { value: "allow" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu chính sách" }));

    await waitFor(() => expect(guardApi.patchPolicy).toHaveBeenCalled());
    const body = vi.mocked(guardApi.patchPolicy).mock.calls[0][0];
    expect(body.base_version).toBe(0);
    expect(body.categories.politics.action).toBe("allow");
    expect(await screen.findByText(/Đã lưu — phiên bản 1/)).toBeTruthy();
  });

  it("khi đang ở override của tenant thì base_version = version hiện tại", async () => {
    vi.mocked(guardApi.getPolicy).mockResolvedValue({ ...POLICY, source: "tenant", version: 4 });
    vi.mocked(guardApi.patchPolicy).mockResolvedValue({ ...POLICY, source: "tenant", version: 5 });
    renderWithClient(<GuardPolicyEditor />);
    await screen.findByText("Chính trị / chủ quyền");
    fireEvent.click(screen.getByRole("button", { name: "Lưu chính sách" }));
    await waitFor(() => expect(guardApi.patchPolicy).toHaveBeenCalled());
    expect(vi.mocked(guardApi.patchPolicy).mock.calls[0][0].base_version).toBe(4);
  });

  it("lỗi 409 (người khác vừa sửa) hiện thông báo xung đột", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(guardApi.patchPolicy).mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({ detail: { error: "VERSION_CONFLICT", detail: "Chính sách đã được người khác cập nhật — tải lại rồi sửa lại." } })),
    );
    renderWithClient(<GuardPolicyEditor />);
    await screen.findByText("Chính trị / chủ quyền");
    fireEvent.click(screen.getByRole("button", { name: "Lưu chính sách" }));
    expect(await screen.findByText(/người khác cập nhật/)).toBeTruthy();
  });

  it("lỗi 422 hiện theo đúng nhóm bị sai", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(guardApi.patchPolicy).mockRejectedValue(
      new ApiError(422, "Unprocessable", JSON.stringify({ detail: { error: "VALIDATION_ERROR", fields: { "categories.politics.action": "hành động chỉ nhận ['allow', 'block', 'escalate']." } } })),
    );
    renderWithClient(<GuardPolicyEditor />);
    await screen.findByText("Chính trị / chủ quyền");
    fireEvent.click(screen.getByRole("button", { name: "Lưu chính sách" }));
    expect(await screen.findByText(/hành động chỉ nhận/)).toBeTruthy();
  });
});

describe("GuardEventsTable", () => {
  it("hiện sự kiện (chỉ chữ đã che) với nhãn nhóm/hành động", async () => {
    renderWithClient(<GuardEventsTable />);
    expect(await screen.findByText("«NAME_0» hoi chuyen chinh tri")).toBeTruthy();
    const table = screen.getByRole("table");
    expect(table.textContent).toContain("Chính trị / chủ quyền");
    expect(table.textContent).toContain("Chặn");
  });

  it("đổi bộ lọc hướng gọi lại API và reset trang", async () => {
    renderWithClient(<GuardEventsTable />);
    await screen.findByText("«NAME_0» hoi chuyen chinh tri");
    fireEvent.change(screen.getByLabelText("Lọc theo hướng"), { target: { value: "output" } });
    await waitFor(() =>
      expect(guardApi.listEvents).toHaveBeenCalledWith(expect.objectContaining({ direction: "output" })));
  });

  it("“Trang sau” dùng con trỏ keyset trả về", async () => {
    renderWithClient(<GuardEventsTable />);
    await screen.findByText("«NAME_0» hoi chuyen chinh tri");
    fireEvent.click(screen.getByRole("button", { name: /Trang sau/ }));
    await waitFor(() =>
      expect(guardApi.listEvents).toHaveBeenCalledWith(expect.objectContaining({ cursor: "9" })));
  });
});

describe("GuardAdminPage", () => {
  it("không có quyền ⇒ hiện cảnh báo rõ ràng, không im lặng trống", async () => {
    const cap = await import("@/lib/useCapability");
    vi.spyOn(cap, "useCapability").mockReturnValue({ allowed: false, resolved: true, loading: false });
    renderWithClient(<GuardAdminPage />);
    expect(await screen.findByText(/chưa được cấp quyền quản trị an toàn nội dung/)).toBeTruthy();
  });

  it("có quyền ⇒ mở tab Thống kê mặc định", async () => {
    const cap = await import("@/lib/useCapability");
    vi.spyOn(cap, "useCapability").mockReturnValue({ allowed: true, resolved: true, loading: false });
    renderWithClient(<GuardAdminPage />);
    expect(await screen.findByText("Tổng quyết định")).toBeTruthy();
  });
});
