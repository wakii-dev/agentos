/**
 * Vòng đời nhân viên số — phần hiển thị quyền (TD-0593) và nạp lại sơ đồ tổ chức
 * sau khi ghi (TD-0594). Luồng gọi endpoint đã chốt ở `pages/WorkforceWorker.test.tsx`.
 *
 * Đỏ khi gỡ:
 *   • bỏ cổng `canWrite` ⇒ người không phải chủ / thiếu `workers.write` vẫn thấy nút;
 *   • bỏ `refreshOrgChart` ⇒ không có lần invalidate `["workforce","org-chart"]`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { WorkerLifecycle } from "@/components/workforce/WorkerLifecycle";
import { api } from "@/lib/api";
import { workforceApi, type Worker } from "@/lib/workforceApi";

vi.mock("@/lib/api", () => ({ api: { me: vi.fn(), isAuthed: () => true } }));

vi.mock("@/lib/workforceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workforceApi")>();
  return { ...actual, workforceApi: { transferWorker: vi.fn(), archiveWorker: vi.fn() } };
});

const WORKER: Worker = {
  worker_id: "wk_01", display_name: "An Kế", job_role: null, org_unit: null,
  owner_sub: "finance.lead", manager_sub: "finance.head",
  visibility: "department", workplace: "workstation", delegation_level: 2, status: "active",
  workflows: [], usage: { runs_30d: 0, ok_rate: null, last_run_at: null },
  open_issues: 0, created_at: "2026-01-02T03:04:05Z", updated_at: null,
};

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><WorkerLifecycle worker={WORKER} /></QueryClientProvider>);
  return { invalidate };
}

const me = (username: string, capabilities: string[]) =>
  vi.mocked(api.me).mockResolvedValue({ username, capabilities });

describe("WorkerLifecycle — quyền hiển thị (TD-0593)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("chủ sở hữu có workers.write ⇒ thấy cả hai thao tác", async () => {
    me("finance.lead", ["workers.read", "workers.write"]);
    renderPanel();
    await waitFor(() => expect(api.me).toHaveBeenCalled());
    expect(await screen.findByRole("button", { name: /Chuyển người sở hữu/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Lưu trữ nhân viên số/ })).toBeTruthy();
  });

  it("có workers.write nhưng KHÔNG phải chủ/quản lý ⇒ chỉ xem", async () => {
    me("someone.else", ["workers.read", "workers.write"]);
    renderPanel();
    expect(await screen.findByText(/Bạn chỉ có quyền xem/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Chuyển người sở hữu/ })).toBeNull();
  });

  it("là người quản lý nhưng thiếu workers.write ⇒ chỉ xem", async () => {
    me("finance.head", ["workers.read"]);
    renderPanel();
    expect(await screen.findByText(/Bạn chỉ có quyền xem/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Lưu trữ nhân viên số/ })).toBeNull();
  });

  it("quản trị (workers.admin) ghi được dù không phải chủ", async () => {
    me("admin.platform", ["workers.read", "workers.write", "workers.admin"]);
    renderPanel();
    await waitFor(() => expect(api.me).toHaveBeenCalled());
    expect(await screen.findByRole("button", { name: /Chuyển người sở hữu/ })).toBeTruthy();
    expect(screen.queryByText(/Bạn chỉ có quyền xem/)).toBeNull();
  });
});

describe("WorkerLifecycle — nạp lại sơ đồ tổ chức (TD-0594)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    me("finance.lead", ["workers.read", "workers.write"]);
  });

  const orgChartInvalidated = (spy: ReturnType<typeof vi.fn>) =>
    spy.mock.calls.some(([filters]) =>
      JSON.stringify((filters as { queryKey?: unknown }).queryKey) === JSON.stringify(["workforce", "org-chart"]));

  it("lưu trữ xong ⇒ invalidate cả ['workers'] lẫn ['workforce','org-chart']", async () => {
    vi.mocked(workforceApi.archiveWorker).mockResolvedValue({ status: "archived", worker_id: "wk_01" });
    const user = userEvent.setup();
    const { invalidate } = renderPanel();
    await user.click(await screen.findByRole("button", { name: /Lưu trữ nhân viên số/ }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Lưu trữ" }));

    await screen.findByText(/Đã lưu trữ An Kế/);
    expect(orgChartInvalidated(invalidate as unknown as ReturnType<typeof vi.fn>)).toBe(true);
  });

  it("chuyển xong ⇒ cũng invalidate ['workforce','org-chart']", async () => {
    vi.mocked(workforceApi.transferWorker).mockResolvedValue({ ...WORKER, owner_sub: "tax.lead" });
    const user = userEvent.setup();
    const { invalidate } = renderPanel();
    await user.click(await screen.findByRole("button", { name: /Chuyển người sở hữu/ }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText("Người sở hữu mới"), "tax.lead");
    await user.click(within(dialog).getByRole("button", { name: "Chuyển" }));

    await screen.findByText(/Đã chuyển An Kế cho tax\.lead/);
    expect(orgChartInvalidated(invalidate as unknown as ReturnType<typeof vi.fn>)).toBe(true);
  });
});
