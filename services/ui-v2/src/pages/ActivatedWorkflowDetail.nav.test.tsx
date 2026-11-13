/**
 * Thông tin & lịch chạy của một quy trình đã kích hoạt — **điều hướng**.
 *
 * Vì sao có file này: O-7 đổi `/teams/workflows/:id` → `/workflows/:id/detail`,
 * và bản đổi đó thay luôn đích của nút "Chạy quy trình" thành
 * `/workflows/:id/detail` — tức CHÍNH trang này. Nút trở thành ngõ cụt (bấm xong
 * vẫn đứng đó), không có test nào bắt được vì trang vẫn render bình thường.
 *
 * Luật chốt (đỏ khi gỡ bản sửa): "Chạy quy trình" PHẢI rời trang này sang
 * `/workflows/:id` — đúng đích mà mọi chỗ khác trong portal dùng
 * (`Workflows.tsx`, `WorkerPanels.tsx`, `WizardFlow.tsx`, `TeachWorkflow.tsx`).
 *
 * Dùng `MemoryRouter` + `Routes` (KHÔNG `createMemoryRouter`): data-router đi qua
 * `Request`/`AbortSignal` của undici và nổ trong môi trường jsdom hiện tại — đó
 * chính là lý do 7/9 test của `TeamCreate.routing.test.tsx` đỏ sẵn trên HEAD.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { ActivatedWorkflowDetailPage } from "@/pages/ActivatedWorkflowDetail";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: { getWorkflow: vi.fn() },
}));

vi.mock("@/components/workflows/ScheduleEditor", () => ({
  ScheduleEditor: () => <div>schedule-editor</div>,
}));

vi.mock("@/components/workflows/WorkflowParamSetsEditor", () => ({ WorkflowParamSetsEditor: () => null }));
vi.mock("@/components/workflows/WorkflowAutoApprovePanel", () => ({ WorkflowAutoApprovePanel: () => null }));
vi.mock("@/components/workflows/WorkflowNotifyRecipientsEditor", () => ({ WorkflowNotifyRecipientsEditor: () => null }));
vi.mock("@/lib/useCapability", () => ({ useCapability: () => ({ allowed: true, resolved: true, loading: false }) }));

vi.mock("@/components/workflows/WorkflowStructure", () => ({
  WorkflowInputSummary: () => <div>inputs</div>,
  WorkflowSteps: () => <div>steps</div>,
}));

/** Hiện URL hiện tại ra DOM để assert đích điều hướng mà không cần data-router. */
function LocationProbe() {
  return <span data-testid="pathname">{useLocation().pathname}</span>;
}

function renderPage() {
  vi.mocked(api.getWorkflow).mockResolvedValue({
    id: "wf-42", name: "Đối soát sổ phụ MB", schedule: null, inputs: [], steps: [],
  } as unknown as Awaited<ReturnType<typeof api.getWorkflow>>);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/workflows/wf-42/detail"]}>
        <LocationProbe />
        <Routes>
          <Route path="/workflows/:workflowId/detail" element={<ActivatedWorkflowDetailPage />} />
          <Route path="/workflows/:id" element={<div>trang-chay-quy-trinh</div>} />
          <Route path="/workflows/drafts" element={<div>danh-sach-nhap</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const pathname = () => screen.getByTestId("pathname").textContent;

describe("ActivatedWorkflowDetail — điều hướng", () => {
  it("'Chạy quy trình' mở trang chạy /workflows/:id (không tự trỏ về chính trang này)", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Chạy quy trình" }));
    await waitFor(() => expect(pathname()).toBe("/workflows/wf-42"));
    expect(await screen.findByText("trang-chay-quy-trinh")).toBeTruthy();
  });

  it("'Về danh sách' mở danh sách bản nháp", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "← Về danh sách" }));
    await waitFor(() => expect(pathname()).toBe("/workflows/drafts"));
  });
});
