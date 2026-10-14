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
      steps: [{ id: "agent_1", name: "An Trâm", description: "" }],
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
});
