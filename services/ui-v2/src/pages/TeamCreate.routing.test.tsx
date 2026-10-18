/**
 * Test routing của trang "Tạo quy trình" (URL là source-of-truth cho sessionId).
 * WizardFlow/WizardEntry được stub để chỉ kiểm tra hợp đồng điều hướng, không kéo
 * theo nội bộ wizard. api được mock để không chạm backend.
 */
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { api } from "@/lib/api";
import { TeamCreatePage } from "@/pages/TeamCreate";

vi.mock("@/lib/api", () => ({
  api: {
    listDrafts: vi.fn(),
    getDraft: vi.fn(),
    deleteDraft: vi.fn(),
  },
}));

// Stub WizardFlow: hiển thị sessionId nhận từ URL + nút thoát (Về danh sách).
vi.mock("@/components/wizard/WizardFlow", () => ({
  WizardFlow: ({ sessionId, onExit }: { sessionId: string; onExit: () => void }) => (
    <div>
      <div>wizard:{sessionId}</div>
      <button onClick={onExit}>exit-stub</button>
    </div>
  ),
}));

// Stub WizardEntry: bấm là gọi onCreated với 1 sessionId giả (mô phỏng tạo draft thành công).
vi.mock("@/components/wizard/WizardEntry", () => ({
  WizardEntry: ({ onCreated }: { onCreated: (sid: string, files: unknown) => void }) => (
    <button
      onClick={() =>
        onCreated("created-99", { inputs: [], expected: null, hasPortal: false, recordings: [] })
      }
    >
      stub-create
    </button>
  ),
}));

function renderAt(entries: string[], index = entries.length - 1) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(
    [
      { path: "/workflows/drafts", element: <TeamCreatePage /> },
      { path: "/workflows/new", element: <TeamCreatePage /> },
      { path: "/workflows/new/:sessionId", element: <TeamCreatePage /> },
      { path: "/workflows/:id/detail", element: <div>activated-workflow-detail</div> },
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

describe("TeamCreate routing", () => {
  it("hiển thị danh sách tại /teams", async () => {
    renderAt(["/workflows/drafts"]);
    expect(await screen.findByText("Nháp A")).toBeTruthy();
  });

  it("mở trực tiếp /teams/:sessionId → khôi phục đúng wizard (refresh / direct URL)", async () => {
    renderAt(["/workflows/new/draft-1"]);
    expect(await screen.findByText("wizard:draft-1")).toBeTruthy();
  });

  it("ID không hợp lệ → điều hướng an toàn về danh sách", async () => {
    const router = renderAt(["/workflows/new/foo.bar"]);
    expect(await screen.findByText("Nháp A")).toBeTruthy();
    expect(screen.queryByText("wizard:foo.bar")).toBeNull();
    expect(router.state.location.pathname).toBe("/workflows/drafts");
  });

  it("bấm 'Tiếp tục thiết lập' → điều hướng tới URL chứa sessionId", async () => {
    const router = renderAt(["/workflows/drafts"]);
    fireEvent.click(await screen.findByText("Tiếp tục thiết lập"));
    expect(await screen.findByText("wizard:draft-1")).toBeTruthy();
    expect(router.state.location.pathname).toBe("/workflows/new/draft-1");
  });

  it("Back/Forward của trình duyệt hoạt động đúng", async () => {
    const router = renderAt(["/workflows/drafts"]);
    fireEvent.click(await screen.findByText("Tiếp tục thiết lập"));
    await screen.findByText("wizard:draft-1");

    await act(async () => {
      await router.navigate(-1);
    });
    expect(router.state.location.pathname).toBe("/workflows/drafts");
    expect(await screen.findByText("Nháp A")).toBeTruthy();

    await act(async () => {
      await router.navigate(1);
    });
    expect(router.state.location.pathname).toBe("/workflows/new/draft-1");
    expect(await screen.findByText("wizard:draft-1")).toBeTruthy();
  });

  it("'Về danh sách' từ wizard → quay lại /teams", async () => {
    const router = renderAt(["/workflows/new/draft-1"]);
    fireEvent.click(await screen.findByText("exit-stub"));
    expect(await screen.findByText("Nháp A")).toBeTruthy();
    expect(router.state.location.pathname).toBe("/workflows/drafts");
  });

  it("tạo draft thành công → điều hướng tới URL chứa sessionId", async () => {
    const router = renderAt(["/workflows/drafts"]);
    fireEvent.click(await screen.findByText(/Tạo quy trình mới/));
    expect(router.state.location.pathname).toBe("/workflows/new");
    fireEvent.click(await screen.findByText("stub-create"));
    expect(await screen.findByText("wizard:created-99")).toBeTruthy();
    expect(router.state.location.pathname).toBe("/workflows/new/created-99");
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

  it("click route gốc Tạo quy trình từ màn tạo mới → trở về danh sách", async () => {
    const router = renderAt(["/workflows/new"]);
    expect(await screen.findByText("stub-create")).toBeTruthy();

    await act(async () => {
      await router.navigate("/workflows/drafts");
    });

    expect(router.state.location.pathname).toBe("/workflows/drafts");
    expect(await screen.findByText("Nháp A")).toBeTruthy();
    expect(screen.queryByText("stub-create")).toBeNull();
  });
});
