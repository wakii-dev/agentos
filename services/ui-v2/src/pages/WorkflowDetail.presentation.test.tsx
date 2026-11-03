import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { WorkflowDetailPage } from "@/pages/WorkflowDetail";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({ api: { getWorkflow: vi.fn() } }));

describe("workflow presentation", () => {
  it("shows the reviewed explanation instead of persona names", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue({
      id: "wf_1", name: "Báo cáo doanh thu", description: "", domain: "", status: "active",
      scheduled: false, schedule: null, inputs: [], required_sessions: [], pending_recordings: [],
      updated_at: null,
      steps: [{ id: "skill_1", name: "An Trâm", description: "" }],
      presentation: { schema_version: 1, overview: "Quy trình tạo báo cáo doanh thu.",
        steps: ["Đọc dữ liệu", "Xuất báo cáo"] },
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const router = createMemoryRouter([{ path: "/workflows/:id", element: <WorkflowDetailPage /> }],
      { initialEntries: ["/workflows/wf_1"] });
    render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>);

    expect(await screen.findByText("Quy trình tạo báo cáo doanh thu.")).toBeTruthy();
    expect(screen.getByText("Đọc dữ liệu")).toBeTruthy();
    expect(screen.queryByText("An Trâm")).toBeNull();
  });

  it("#1778: quy trình tên rỗng ⇒ tiêu đề h1 là tên dự phòng kèm mã, không để trống", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue({
      id: "cross_domain.fptshop_overview.v1", name: "", description: "", domain: "", status: "published",
      scheduled: false, schedule: null, inputs: [], required_sessions: [], pending_recordings: [],
      updated_at: null, steps: [], presentation: null,
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const router = createMemoryRouter([{ path: "/workflows/:id", element: <WorkflowDetailPage /> }],
      { initialEntries: ["/workflows/cross_domain.fptshop_overview.v1"] });
    render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>);
    const h1 = await screen.findByRole("heading", { level: 1 });
    expect(h1.textContent).toBe("Quy trình chưa đặt tên (…_overview.v1)");
  });
});
