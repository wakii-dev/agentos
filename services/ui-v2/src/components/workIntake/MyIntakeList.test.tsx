/**
 * work-intake T-19 — "Việc của tôi": dòng có mã (hoặc "Bản nháp"), link chi tiết / form kể việc theo trạng thái, lọc
 * trạng thái gọi lại `listMine`, "Xem thêm" theo `next_cursor`, danh sách rỗng.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { WorkIntakeSummary } from "@/lib/workIntakeTypes";

vi.mock("@/lib/workIntakeApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workIntakeApi")>();
  return { ...actual, workIntakeApi: { ...actual.workIntakeApi, listMine: vi.fn() } };
});

const { workIntakeApi } = await import("@/lib/workIntakeApi");
const { MyIntakeList, mineRowPath } = await import("@/components/workIntake/MyIntakeList");

function row(over: Partial<WorkIntakeSummary>): WorkIntakeSummary {
  return {
    intake_id: "wi-1", code: "OS-0001", tenant_id: "t1", tenant_name: null, submitter_sub: "sub1", workplace_mode: "office", workplace_chain: "t1", workplace_chain_name: null,
    title: "Đối soát", status: "submitted", lane: null, assignee_sub: null, duplicate_level: null, duplicate_status: null,
    hours_per_month: null, submitted_at: null, created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", ...over,
  };
}

function renderList() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter><MyIntakeList /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.mocked(workIntakeApi.listMine).mockReset();
});

describe("MyIntakeList", () => {
  it("dòng có mã link chi tiết; bản nháp link form kể việc; Xem thêm theo cursor", async () => {
    vi.mocked(workIntakeApi.listMine)
      .mockResolvedValueOnce({ items: [row({}), row({ intake_id: "wi-2", code: null, status: "draft", title: "Nháp" })], next_cursor: "c1", has_more: true })
      .mockResolvedValueOnce({ items: [row({ intake_id: "wi-3", code: "OS-0003", status: "live" })], next_cursor: null, has_more: false });
    renderList();
    expect((await screen.findByRole("link", { name: "OS-0001" })).getAttribute("href")).toBe("/work-intake/wi-1");
    expect(screen.getByRole("link", { name: "Bản nháp" }).getAttribute("href")).toBe("/work-intake/wi-2/story");
    expect(screen.getAllByRole("cell", { name: "Khối văn phòng" })).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Xem thêm" }));
    expect(await screen.findByRole("link", { name: "OS-0003" })).toBeTruthy();
    expect(workIntakeApi.listMine).toHaveBeenLastCalledWith({ status: undefined, cursor: "c1" });
    expect(screen.queryByRole("button", { name: "Xem thêm" })).toBeNull();
  });

  it("lọc trạng thái gọi lại listMine với status", async () => {
    vi.mocked(workIntakeApi.listMine).mockResolvedValue({ items: [row({})], next_cursor: null, has_more: false });
    renderList();
    await screen.findByRole("link", { name: "OS-0001" });
    fireEvent.change(screen.getByLabelText("Trạng thái"), { target: { value: "need_info" } });
    await waitFor(() => expect(workIntakeApi.listMine).toHaveBeenLastCalledWith({ status: "need_info", cursor: null }));
  });

  it("rỗng ⇒ EmptyState", async () => {
    vi.mocked(workIntakeApi.listMine).mockResolvedValue({ items: [], next_cursor: null, has_more: false });
    renderList();
    expect(await screen.findByText("Chưa có phiếu nào")).toBeTruthy();
  });

  it("mineRowPath: draft/asking ⇒ /story", () => {
    expect(mineRowPath({ intake_id: "a b", status: "asking" })).toBe("/work-intake/a%20b/story");
    expect(mineRowPath({ intake_id: "x", status: "need_info" })).toBe("/work-intake/x");
  });
});
