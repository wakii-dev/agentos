/**
 * Danh sách bản nháp (`/workflows/drafts`) — huy hiệu giai đoạn và ô tìm (#1735).
 * `phase` là mã durable của backend (`recruit` | `propose` | `orchestrate` | `trial` | `activate`):
 * người dùng phải đọc tên bước (cùng chữ với thanh bước của biểu mẫu), không phải mã tiếng Anh.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { api } from "@/lib/api";
import { TeamCreatePage } from "@/pages/TeamCreate";

vi.mock("@/lib/api", () => ({ api: { listDrafts: vi.fn(), getDraft: vi.fn(), deleteDraft: vi.fn() } }));

const item = (id: string, name: string, phase: string) =>
  ({ session_id: id, name, status: "draft", phase, updated_at: "2026-01-01T00:00:00Z" });

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter><TeamCreatePage /></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  vi.mocked(api.listDrafts).mockResolvedValue({
    items: [
      item("a", "Onboarding nhân sự mới", "recruit"),
      item("b", "Đối soát ví điện tử", "trial"),
      item("c", "Quy trình lạ", "brand_new_phase"),
    ],
    page: 1, page_size: 100, total: 3,
  });
});
afterEach(() => vi.clearAllMocks());

describe("TeamCreate — huy hiệu giai đoạn", () => {
  it("hiện tên bước người dùng hiểu, không in mã `recruit`/`trial`", async () => {
    renderPage();
    await screen.findByText("Onboarding nhân sự mới");
    expect(screen.getByText("Cung cấp thông tin")).toBeTruthy();
    expect(screen.getByText("Xem lại & lịch chạy")).toBeTruthy();
    expect(screen.queryByText("recruit")).toBeNull();
    expect(screen.queryByText("trial")).toBeNull();
    // giai đoạn lạ ⇒ mã làm đẹp, không nổ
    expect(screen.getByText("Brand new phase")).toBeTruthy();
  });
});

describe("TeamCreate — ô tìm theo tên", () => {
  it("lọc theo tên, không khớp thì báo rõ, xoá ô thì đủ danh sách", async () => {
    renderPage();
    await screen.findByText("Onboarding nhân sự mới");
    const box = screen.getByRole("searchbox", { name: "Tìm theo tên" });
    fireEvent.change(box, { target: { value: "đối soát" } });
    expect(screen.getByText("Đối soát ví điện tử")).toBeTruthy();
    expect(screen.queryByText("Onboarding nhân sự mới")).toBeNull();
    fireEvent.change(box, { target: { value: "zzz" } });
    expect(screen.getByText("Không có quy trình nào khớp “zzz”.")).toBeTruthy();
    fireEvent.change(box, { target: { value: "" } });
    expect(screen.getByText("Onboarding nhân sự mới")).toBeTruthy();
    expect(screen.getByText("Đối soát ví điện tử")).toBeTruthy();
  });
});
