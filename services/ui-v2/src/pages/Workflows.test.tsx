/** TD-0530: trạng thái rỗng trỏ sang tab theo NHÃN NAV hiện hành ("Dạy việc"). */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { WorkflowsPage } from "@/pages/Workflows";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({ api: { listWorkflows: vi.fn() } }));

describe("trang Chạy quy trình — trạng thái rỗng", () => {
  it("nói sang tab “Dạy việc”, không còn chữ cũ “Tạo quy trình”", async () => {
    vi.mocked(api.listWorkflows).mockResolvedValue({ items: [], page: 1, page_size: 100, total: 0 });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter><WorkflowsPage /></MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText(/Sang tab “Dạy việc”/)).toBeTruthy();
    expect(screen.queryByText(/Tạo quy trình/)).toBeNull();
  });
});
