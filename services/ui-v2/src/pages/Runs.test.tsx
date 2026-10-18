/**
 * Ca làm — tab "Đang chờ" phải chứa MỌI ca làm đang chờ người.
 *
 * Trước bản sửa này tab lọc bằng một danh sách chép tay
 * `["pending","awaiting_approval","queued"]`, nên ca làm đỗ vì thiếu phiên đăng
 * nhập (`awaiting_login` — v3-teach-byot O-5) không xuất hiện ở đúng chỗ người
 * dùng sẽ tìm, và Badge hiện nguyên chuỗi máy. Hai điều đó là nửa Portal của câu
 * Design "thông báo Portal + Cowork".
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { RunsPage } from "@/pages/Runs";
import { api } from "@/lib/api";
import type { Paginated, RunBrief } from "@/lib/types";

const NOW = new Date().toISOString();

function run(run_id: string, status: string, workflow_name: string): RunBrief {
  return {
    run_id,
    workflow_id: "wf_leave_request",
    workflow_name,
    status,
    started_at: NOW,
    finished_at: null,
    initiator: "finance.lead",
    duration_ms: null,
    workflow_created_by: "finance.lead",
    created_at: NOW,
  };
}

const RUNS: RunBrief[] = [
  run("run_login", "awaiting_login", "Xin nghỉ phép"),
  run("run_approval", "awaiting_approval", "Tạm ứng công tác"),
  run("run_done", "succeeded", "Đối soát ví"),
];

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <RunsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const page = (items: RunBrief[]): Paginated<RunBrief> => ({
  items, page: 1, page_size: 20, total: items.length,
});

beforeEach(() => {
  vi.restoreAllMocks();
  // Không có hồ sơ ⇒ tab "Của tôi" không lọc theo người, nên test nói về trạng
  // thái chứ không về danh tính.
  vi.spyOn(api, "currentUser").mockReturnValue(null);
  vi.spyOn(api, "listRuns").mockResolvedValue(page(RUNS));
});

describe("RunsPage — tab Đang chờ", () => {
  it("nhãn tab là 'Đang chờ' (không phải 'Chờ duyệt'): tab giữ cả hai lý do chờ", async () => {
    renderPage();
    await screen.findByText("Xin nghỉ phép");
    expect(screen.getByRole("button", { name: "Đang chờ" })).toBeTruthy();
  });

  it("ca làm đỗ chờ đăng nhập nằm trong tab, ca làm đã xong thì không", async () => {
    renderPage();
    await screen.findByText("Đối soát ví");

    fireEvent.click(screen.getByRole("button", { name: "Đang chờ" }));

    await waitFor(() => expect(screen.queryByText("Đối soát ví")).toBeNull());
    expect(screen.getByText("Xin nghỉ phép")).toBeTruthy();
    expect(screen.getByText("Tạm ứng công tác")).toBeTruthy();
  });

  it("Badge hiện nhãn tiếng Việt, không lọt chuỗi máy `awaiting_login`", async () => {
    renderPage();
    await screen.findByText("Xin nghỉ phép");
    expect(screen.getByText("Chờ đăng nhập")).toBeTruthy();
    expect(screen.queryByText("awaiting_login")).toBeNull();
  });

  it("tab Lỗi vẫn chỉ giữ ca làm lỗi (không kéo theo trạng thái đỗ)", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue(page([...RUNS, run("run_bad", "failed", "Nộp thuế")]));
    renderPage();
    await screen.findByText("Xin nghỉ phép");

    fireEvent.click(screen.getByRole("button", { name: "Lỗi" }));

    await waitFor(() => expect(screen.queryByText("Xin nghỉ phép")).toBeNull());
    expect(screen.getByText("Nộp thuế")).toBeTruthy();
  });
});
