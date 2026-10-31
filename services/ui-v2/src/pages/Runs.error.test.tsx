/**
 * Ca làm — GET danh sách lỗi (#1653): chỉ hiện lỗi tải, KHÔNG kết luận "Không có ca làm nào
 * khớp" khi chưa có phản hồi thành công. Đối chứng: GET 200 với items=[] vẫn hiện trạng thái rỗng.
 * Đỏ khi gỡ bản sửa: điều kiện EmptyState bỏ `loadFailed` ⇒ test đầu đỏ.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RunsPage } from "@/pages/Runs";
import { api } from "@/lib/api";

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><RunsPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "currentUser").mockReturnValue(null);
});

describe("RunsPage — lỗi tải danh sách (#1653)", () => {
  it("GET 503 ⇒ chỉ báo lỗi tải, không hiện 'Không có ca làm nào khớp'", async () => {
    vi.spyOn(api, "listRuns").mockRejectedValue(new Error("503"));
    renderPage();
    await screen.findByText("Không tải được lịch sử.");
    expect(screen.queryByText("Không có ca làm nào khớp")).toBeNull();
  });

  it("GET 200 với items=[] ⇒ vẫn hiện trạng thái rỗng, không có lỗi", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ items: [], page: 1, page_size: 20, total: 0 });
    renderPage();
    await waitFor(() => expect(screen.getByText("Không có ca làm nào khớp")).toBeTruthy());
    expect(screen.queryByText("Không tải được lịch sử.")).toBeNull();
  });
});
