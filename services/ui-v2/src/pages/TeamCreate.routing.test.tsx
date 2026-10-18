/**
 * Điều hướng của trang **danh sách quy trình** (`/workflows/drafts`).
 *
 * Bảng route dưới đây là **bảng thật của `App.tsx`** (đã đọc, không suy đoán):
 *
 * | đường                        | trang                        |
 * |------------------------------|------------------------------|
 * | `/workflows/drafts`          | `TeamCreatePage` (file này)   |
 * | `/workflows/new`             | `TeachWorkflowPage`           |
 * | `/workflows/new/:sessionId`  | `TeachWorkflowPage`           |
 * | `/workflows/:workflowId/detail` | `ActivatedWorkflowDetailPage` |
 *
 * Vì sao phải viết lại (O-5 phần b): bản trước ghim một bảng **không tồn tại** — nó
 * mount `TeamCreatePage` ở cả `/workflows/new` và `/workflows/new/:sessionId` rồi kiểm
 * wizard hiện ra ở đó. Một test ghim sai bảng còn tệ hơn không có test: nó biến hai
 * nhánh chết thành "có kiểm thử", nên không ai dám xoá.
 *
 * `TeachWorkflow` được stub để chỉ kiểm **hợp đồng điều hướng** (đường nào mở trang
 * nào, bấm gì thì đi đâu), không kéo theo nội bộ trang Dạy việc. `api` được mock để
 * không chạm backend.
 */
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryRouter, useParams } from "react-router-dom";
import { api } from "@/lib/api";
import { TeamCreatePage } from "@/pages/TeamCreate";

vi.mock("@/lib/api", () => ({
  api: {
    listDrafts: vi.fn(),
    getDraft: vi.fn(),
    deleteDraft: vi.fn(),
  },
}));

/**
 * Chỗ của trang Dạy việc trong bảng route. In mã phiên đọc từ URL (hoặc `new` khi
 * đường không mang tham số) để test chứng minh được "đường nào mở nó, với tham số nào"
 * mà không kéo theo nội bộ `TeachWorkflowPage`.
 */
function TeachStub() {
  const { sessionId } = useParams<{ sessionId?: string }>();
  return <div>teach:{sessionId ?? "new"}</div>;
}

/** Bảng route THẬT của `App.tsx` cho vùng `/workflows/*` (xem docstring đầu file). */
function renderAt(entries: string[], index = entries.length - 1) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(
    [
      { path: "/workflows/drafts", element: <TeamCreatePage /> },
      { path: "/workflows/new", element: <TeachStub /> },
      { path: "/workflows/new/:sessionId", element: <TeachStub /> },
      { path: "/workflows/:workflowId/detail", element: <div>activated-workflow-detail</div> },
    ],
    { initialEntries: entries, initialIndex: index },
  );
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

beforeEach(() => {
  vi.mocked(api.listDrafts).mockResolvedValue({
    items: [{ session_id: "draft-1", name: "Nháp A", status: "draft", phase: "setup", updated_at: "2026-01-01T00:00:00Z" }],
    page: 1,
    page_size: 100,
    total: 1,
  });
  vi.mocked(api.deleteDraft).mockResolvedValue({});
  vi.mocked(api.getDraft).mockResolvedValue({ data: { activation: { workflow_id: "wf-42" } } });
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("danh sách quy trình — điều hướng", () => {
  it("hiển thị danh sách tại /workflows/drafts", async () => {
    renderAt(["/workflows/drafts"]);
    expect(await screen.findByText("Nháp A")).toBeTruthy();
  });

  it("bấm 'Tiếp tục thiết lập' → mở trang Dạy việc với mã phiên trên URL", async () => {
    const router = renderAt(["/workflows/drafts"]);
    fireEvent.click(await screen.findByText("Tiếp tục thiết lập"));
    expect(router.state.location.pathname).toBe("/workflows/new/draft-1");
    expect(await screen.findByText("teach:draft-1")).toBeTruthy();
  });

  it("bấm 'Tạo quy trình mới' → mở trang Dạy việc (chưa có phiên)", async () => {
    const router = renderAt(["/workflows/drafts"]);
    fireEvent.click(await screen.findByText(/Tạo quy trình mới/));
    expect(router.state.location.pathname).toBe("/workflows/new");
    expect(await screen.findByText("teach:new")).toBeTruthy();
  });

  it("Back/Forward của trình duyệt hoạt động đúng", async () => {
    const router = renderAt(["/workflows/drafts"]);
    fireEvent.click(await screen.findByText("Tiếp tục thiết lập"));
    await screen.findByText("teach:draft-1");

    await act(async () => {
      await router.navigate(-1);
    });
    expect(router.state.location.pathname).toBe("/workflows/drafts");
    expect(await screen.findByText("Nháp A")).toBeTruthy();

    await act(async () => {
      await router.navigate(1);
    });
    expect(router.state.location.pathname).toBe("/workflows/new/draft-1");
    expect(await screen.findByText("teach:draft-1")).toBeTruthy();
  });

  it("quy trình đã kích hoạt → mở đúng trang thông tin và lịch chạy", async () => {
    vi.mocked(api.listDrafts).mockResolvedValue({
      items: [{ session_id: "active-1", name: "Quy trình A", status: "activated" }],
      page: 1,
      page_size: 100,
      total: 1,
    });
    const router = renderAt(["/workflows/drafts"]);

    fireEvent.click(await screen.findByRole("tab", { name: /Đã kích hoạt/ }));
    fireEvent.click(await screen.findByText("Thông tin & lịch chạy"));

    expect(await screen.findByText("activated-workflow-detail")).toBeTruthy();
    expect(api.getDraft).toHaveBeenCalledWith("active-1");
    expect(router.state.location.pathname).toBe("/workflows/wf-42/detail");
  });
});

/**
 * O-5 phần b — cổng chống hồi quy: trang này **không** được render wizard ở bất kỳ
 * đường nào. Đỏ nếu ai đó mang `WizardEntry`/`WizardFlow` trở lại `TeamCreate.tsx`.
 */
describe("danh sách quy trình — không còn nhánh wizard chết", () => {
  it("/workflows/drafts chỉ render danh sách, không render wizard", async () => {
    renderAt(["/workflows/drafts"]);
    expect(await screen.findByText("Nháp A")).toBeTruthy();
    expect(screen.queryByText(/stub-create/)).toBeNull();
    expect(screen.queryByText(/^wizard:/)).toBeNull();
  });

  it("mount trang này ở /workflows/new/:sessionId vẫn chỉ ra danh sách (không wizard)", async () => {
    // Chứng minh nhánh `:sessionId` đã biến mất khỏi CHÍNH component: dù có người mount
    // nó ở một đường có tham số, nó không còn tự biến thành wizard.
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const router = createMemoryRouter(
      [{ path: "/workflows/new/:sessionId", element: <TeamCreatePage /> }],
      { initialEntries: ["/workflows/new/draft-1"] },
    );
    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Nháp A")).toBeTruthy();
    expect(screen.queryByText(/^wizard:/)).toBeNull();
  });
});
