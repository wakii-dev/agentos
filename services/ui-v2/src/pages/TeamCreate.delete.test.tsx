/**
 * #1728 — "Xóa" bản nháp ở `/workflows/drafts` phải qua hộp xác nhận chung
 * (`ConfirmDialog`), không gửi DELETE ngay.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { api } from "@/lib/api";
import { TeamCreatePage } from "@/pages/TeamCreate";

vi.mock("@/lib/api", () => ({
  api: { listDrafts: vi.fn(), getDraft: vi.fn(), deleteDraft: vi.fn() },
}));

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/workflows/drafts"]}>
        <TeamCreatePage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.mocked(api.listDrafts).mockResolvedValue({
    items: [
      { session_id: "draft-1", name: "Nháp A", status: "draft", phase: "setup", updated_at: "2026-01-01T00:00:00Z" },
      { session_id: "act-1", name: "Quy trình B", status: "activated", updated_at: "2026-01-02T00:00:00Z" },
    ],
    page: 1,
    page_size: 100,
    total: 2,
  });
  vi.mocked(api.deleteDraft).mockResolvedValue({});
});

afterEach(() => vi.clearAllMocks());

describe("xóa bản nháp có hộp xác nhận (#1728)", () => {
  it("bấm Xóa chỉ mở hộp — chưa gửi DELETE; Huỷ không gửi", async () => {
    renderPage();
    await screen.findByText("Nháp A");
    fireEvent.click(screen.getByRole("button", { name: "Xóa" }));
    const dialog = await screen.findByRole("dialog", { name: /Xóa bản nháp Nháp A\?/ });
    expect(within(dialog).getByText(/không thể hoàn tác/)).toBeTruthy();
    expect(api.deleteDraft).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Huỷ" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(api.deleteDraft).not.toHaveBeenCalled();
  });

  it("xác nhận trong hộp mới gọi DELETE đúng bản nháp", async () => {
    renderPage();
    await screen.findByText("Nháp A");
    fireEvent.click(screen.getByRole("button", { name: "Xóa" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Xóa" }));
    await waitFor(() => expect(api.deleteDraft).toHaveBeenCalledWith("draft-1"));
    expect(api.deleteDraft).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  // BE `delete_draft` với mục activated KHÔNG xóa: lưu trữ workflow + huỷ lịch ⇒ chữ phải nói đúng điều đó.
  it("tab Đã kích hoạt: hộp nói NGỪNG KÍCH HOẠT, không nói xóa vĩnh viễn; xác nhận gọi DELETE", async () => {
    renderPage();
    await screen.findByText("Nháp A");
    fireEvent.click(screen.getByRole("tab", { name: /Đã kích hoạt/ }));
    await screen.findByText("Quy trình B");
    expect(screen.queryByRole("button", { name: "Xóa" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Ngừng kích hoạt" }));
    const dialog = await screen.findByRole("dialog", { name: /Ngừng kích hoạt quy trình Quy trình B\?/ });
    expect(within(dialog).getByText(/lưu trữ và lịch chạy tự động bị huỷ/)).toBeTruthy();
    expect(within(dialog).queryByText(/xóa vĩnh viễn|Xóa bản nháp/)).toBeNull();
    expect(api.deleteDraft).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Ngừng kích hoạt" }));
    await waitFor(() => expect(api.deleteDraft).toHaveBeenCalledWith("act-1"));
    expect(api.deleteDraft).toHaveBeenCalledTimes(1);
  });
});
