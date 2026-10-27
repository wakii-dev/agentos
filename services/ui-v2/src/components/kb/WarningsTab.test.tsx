import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { WarningsTab } from "@/components/kb/WarningsTab";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbWarningList } from "@/lib/kbLifecycleTypes";

vi.mock("@/lib/kbLifecycleApi", () => ({ kbLifecycleApi: { listWarnings: vi.fn() } }));

const LIST: KbWarningList = {
  day: "2026-10-27",
  counts: { empty_faq_serving: 1, cutover_overdue: 1, expiring_soon: 0 },
  items: [
    {
      kind: "empty_faq_serving", document_id: 11, display_code: "VB-2026-00011", title: "Nội quy",
      uploader_username: "hr.author", category_id: 1, department_slug: "hr", since: "2026-10-20T00:00:00Z",
    },
    {
      kind: "cutover_overdue", document_id: 21, display_code: "VB-2026-00021", title: "Quy định mới",
      uploader_username: null, category_id: 2, department_slug: "finance", since: "2026-10-25",
      supersedes_id: 3, supersedes_display_code: "VB-2025-00031",
      pending_faq: [{ faq_id: 5, display_seq: 2, question: "Nghỉ phép mấy ngày?" }],
    },
  ],
};

function Probe() {
  return <output data-testid="location-search">{useLocation().search}</output>;
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/kb-admin"]}>
        <WarningsTab />
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbLifecycleApi.listWarnings).mockResolvedValue(LIST);
});

describe("R-15 — tab Cảnh báo", () => {
  it("hiện số đếm theo loại (từ server) và danh sách", async () => {
    renderTab();
    expect(await screen.findByText("Nội quy", { exact: false })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Tất cả\s*2/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Cutover hoãn quá hạn\s*1/ })).toBeTruthy();
    expect(screen.getByText(/Còn 1 FAQ chưa duyệt: Nghỉ phép mấy ngày\?/)).toBeTruthy();
    expect(screen.getByText("Thay cho: VB-2025-00031")).toBeTruthy();
  });

  it("lọc theo loại là chip trên danh sách đã tải", async () => {
    renderTab();
    await screen.findByText("Nội quy", { exact: false });
    fireEvent.click(screen.getByRole("button", { name: /Cutover hoãn quá hạn/ }));
    expect(screen.queryByText("Nội quy", { exact: false })).toBeNull();
    expect(screen.getByText("Quy định mới", { exact: false })).toBeTruthy();
  });

  it("lọc phòng ban đi ở server", async () => {
    renderTab();
    await screen.findByText("Nội quy", { exact: false });
    fireEvent.change(screen.getByLabelText("Phòng ban"), { target: { value: "hr" } });
    await waitFor(() => expect(kbLifecycleApi.listWarnings).toHaveBeenCalledWith({ department: "hr" }));
  });

  it("“Mở văn bản” chuyển sang tab Văn bản qua router (?tab=documents&doc=id)", async () => {
    renderTab();
    fireEvent.click(await screen.findByRole("button", { name: "Mở văn bản: Nội quy" }));
    expect(screen.getByTestId("location-search").textContent).toBe("?tab=documents&doc=11");
  });

  it("không có cảnh báo ⇒ trạng thái rỗng nói rõ", async () => {
    vi.mocked(kbLifecycleApi.listWarnings).mockResolvedValue({ day: "2026-10-27", counts: {}, items: [] });
    renderTab();
    expect(await screen.findByText("Không có cảnh báo")).toBeTruthy();
  });
});
