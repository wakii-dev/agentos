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
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { RunsPage } from "@/pages/Runs";
import { api } from "@/lib/api";
import { WAITING_RUN_STATUSES } from "@/lib/labels";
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
  vi.spyOn(api, "listWorkflows").mockResolvedValue({ items: [], page: 1, page_size: 100, total: 0 });
});

describe("RunsPage — tab Đang chờ", () => {
  it("nhãn tab là 'Đang chờ' (không phải 'Chờ duyệt'): tab giữ cả hai lý do chờ", async () => {
    renderPage();
    await screen.findByText("Xin nghỉ phép");
    expect(screen.getByRole("button", { name: "Đang chờ" })).toBeTruthy();
  });

  // Sửa theo spec ui-ux-polish-wave-1 R-B4: lọc do MÁY CHỦ (status=…), không còn lọc client trên trang;
  // test cũ chốt lọc client nên đổi sang chốt tham số gửi đi + bảng hiện đúng phần máy chủ trả.
  it("tab Đang chờ gửi đủ tập WAITING_RUN_STATUSES (có chờ đăng nhập) và hiện đúng ca máy chủ trả", async () => {
    const spy = vi.spyOn(api, "listRuns").mockImplementation(async (p) => page(p?.status ? RUNS.slice(0, 2) : RUNS));
    renderPage();
    await screen.findAllByText("Đối soát ví");
    const rows = () => within(screen.getByRole("table"));

    fireEvent.click(screen.getByRole("button", { name: "Đang chờ" }));

    await waitFor(() => expect(rows().queryByText("Đối soát ví")).toBeNull());
    expect(rows().getByText("Xin nghỉ phép")).toBeTruthy();
    expect(rows().getByText("Tạm ứng công tác")).toBeTruthy();
    expect(spy.mock.calls.at(-1)![0]!.status).toEqual([...WAITING_RUN_STATUSES]);
    expect(WAITING_RUN_STATUSES).toContain("awaiting_login");
  });

  it("Badge hiện nhãn tiếng Việt, không lọt chuỗi máy `awaiting_login`", async () => {
    renderPage();
    await screen.findAllByText("Xin nghỉ phép");
    expect(screen.getByText("Chờ đăng nhập")).toBeTruthy();
    expect(screen.queryByText("awaiting_login")).toBeNull();
  });

  it("tab Lỗi chỉ gửi status=failed (không kéo theo trạng thái đỗ) và hiện ca máy chủ trả", async () => {
    const bad = run("run_bad", "failed", "Nộp thuế");
    const spy = vi.spyOn(api, "listRuns").mockImplementation(async (p) => page(p?.status ? [bad] : [...RUNS, bad]));
    renderPage();
    await screen.findAllByText("Xin nghỉ phép");
    const rows = () => within(screen.getByRole("table"));

    fireEvent.click(screen.getByRole("button", { name: "Lỗi" }));

    await waitFor(() => expect(rows().queryByText("Xin nghỉ phép")).toBeNull());
    expect(rows().getByText("Nộp thuế")).toBeTruthy();
    expect(spy.mock.calls.at(-1)![0]!.status).toEqual(["failed"]);
  });
});

describe("RunsPage — ô 'Lọc theo quy trình' hiện tên, không hiện id thô (#1702)", () => {
  const withWf = (id: string, name: string | null, runId: string): RunBrief => ({ ...run(runId, "succeeded", name ?? ""), workflow_id: id, workflow_name: name });

  it("lựa chọn là TÊN (tra qua danh sách quy trình khi bản ghi không có), value vẫn là id", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue(page([
      withWf("wf_hr_12.fptshop", "Nghỉ phép", "r1"),
      withWf("custom.e2e_x_204b50", null, "r2"),
    ]));
    vi.spyOn(api, "listWorkflows").mockResolvedValue({
      items: [{ id: "custom.e2e_x_204b50", name: "Kiểm thử đầu cuối" }], page: 1, page_size: 100, total: 1,
    } as never);
    renderPage();
    const select = (await screen.findByLabelText("Lọc theo quy trình")) as HTMLSelectElement;
    await waitFor(() => expect(Array.from(select.options).map((o) => o.textContent)).toContain("Kiểm thử đầu cuối"));
    const opts = Array.from(select.options);
    expect(opts.map((o) => o.textContent)).toEqual(["Tất cả quy trình", "Kiểm thử đầu cuối", "Nghỉ phép"]);
    expect(opts.find((o) => o.textContent === "Nghỉ phép")!.value).toBe("wf_hr_12.fptshop");
    expect(select.textContent).not.toMatch(/wf_hr_12|custom\.e2e/);
  });

  it("không tra được tên ⇒ tên dự phòng kèm mã (không để trống); cùng tên khác chuỗi ⇒ thêm id để phân biệt", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue(page([
      withWf("wf_hr_12.fptshop", "Nghỉ phép", "r1"),
      withWf("wf_hr_12.long_chau", "Nghỉ phép", "r2"),
      withWf("wf_unknown_9", null, "r3"),
    ]));
    renderPage();
    const select = (await screen.findByLabelText("Lọc theo quy trình")) as HTMLSelectElement;
    await waitFor(() => expect(select.options.length).toBe(4));
    const labels = Array.from(select.options).map((o) => o.textContent);
    expect(labels).toContain("Nghỉ phép · wf_hr_12.fptshop");
    expect(labels).toContain("Nghỉ phép · wf_hr_12.long_chau");
    expect(labels).toContain("Quy trình chưa đặt tên (wf_unknown_9)");
  });
});

describe("RunsPage — quy trình tên rỗng (#1781)", () => {
  const unnamed = (runId: string, over: Partial<RunBrief> = {}): RunBrief => ({
    ...run(runId, "succeeded", ""), workflow_id: "cross_domain.fptshop_overview.v1", workflow_name: "", ...over,
  });

  it("bảng: tên rỗng/khoảng trắng ⇒ tên dự phòng như #1778 (không còn ô trống chỉ có mã ca làm)", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue(page([unnamed("r1"), unnamed("r2", { workflow_name: "   " }), run("r3", "succeeded", "Có tên")]));
    renderPage();
    const table = await screen.findByRole("table");
    await waitFor(() => expect(within(table).getAllByText("Quy trình chưa đặt tên (…_overview.v1)")).toHaveLength(2));
    expect(within(table).getByText("Có tên")).toBeTruthy();
  });

  it("CSV: cột workflow dùng cùng tên dự phòng; tên bắt đầu bằng = vẫn bị vô hiệu hoá công thức", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue(page([unnamed("r1"), run("r2", "succeeded", "=HYPERLINK(\"x\")")]));
    let blob: Blob | null = null;
    const create = vi.fn((b: Blob) => { blob = b; return "blob:test"; });
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    renderPage();
    await screen.findByRole("table");
    fireEvent.click(screen.getByRole("button", { name: "Xuất CSV" }));
    expect(blob).not.toBeNull();
    const text = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(blob as unknown as Blob);
    });
    const lines = text.replace(/^\ufeff/, "").split("\n");
    expect(lines[1].split(",")[1]).toBe("Quy trình chưa đặt tên (…_overview.v1)");
    // #1783: mã quy trình ĐẦY ĐỦ ở cột riêng (cột tên chỉ có mã rút gọn); tiêu đề cột qua t().
    expect(lines[0]).toBe("run_id,workflow,status,started_at,finished_at,creator,initiator,workflow_id");
    expect(lines[1].split(",")[7]).toBe("cross_domain.fptshop_overview.v1");
    expect(lines[1]).not.toContain("…_overview.v1,"); // cột tên vẫn là tên dự phòng; không lẫn vào cột id
    expect(lines[2].split(",").at(-1)).toBe("wf_leave_request");
    expect(lines[2]).toContain("\"'=HYPERLINK(");
  });

  it("ô lọc + tìm theo tên dự phòng", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue(page([unnamed("r1")]));
    renderPage();
    const select = (await screen.findByLabelText("Lọc theo quy trình")) as HTMLSelectElement;
    await waitFor(() => expect(Array.from(select.options).map((o) => o.textContent)).toContain("Quy trình chưa đặt tên (…_overview.v1)"));
  });
});

