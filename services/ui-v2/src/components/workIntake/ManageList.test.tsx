/**
 * work-intake T-19 — màn Quản lý: bộ lọc ghi lên URL và `listManage` nhận đúng bộ lọc đó; URL có sẵn ⇒ bộ lọc ban
 * đầu; xuất gọi `exportFile` với cùng bộ lọc + định dạng; 422 (quá 5000 dòng) hiện nguyên văn câu server.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { ApiError } from "@/lib/http";
import type { WorkIntakePage, WorkIntakeSettings } from "@/lib/workIntakeTypes";

const h = vi.hoisted(() => ({ caps: ["work_intake.manage"] as string[] }));
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: (p: string) => h.caps.includes(p), resolved: true, loading: false }),
}));
vi.mock("@/lib/workIntakeApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workIntakeApi")>();
  return { ...actual, workIntakeApi: { ...actual.workIntakeApi, listManage: vi.fn(), settings: vi.fn(), exportFile: vi.fn() } };
});
vi.mock("@/lib/fileDownload", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/fileDownload")>();
  return { ...actual, saveExportFile: vi.fn() };
});

const { workIntakeApi } = await import("@/lib/workIntakeApi");
const { saveExportFile } = await import("@/lib/fileDownload");
const { ManageList } = await import("@/components/workIntake/ManageList");
const { filtersFromParams, filtersToParams } = await import("@/components/workIntake/ManageFilters");

const PAGE: WorkIntakePage = {
  items: [{
    intake_id: "wi-1", code: "OS-0007", tenant_id: "t1", tenant_name: "FPT Shop", submitter_sub: "sub1", workplace_mode: "office", workplace_chain: "t1", workplace_chain_name: null,
    title: "Đối soát ngân hàng", status: "submitted", lane: null, assignee_sub: null, duplicate_level: "possible",
    duplicate_status: "ok", hours_per_month: 12.5, submitted_at: "2026-12-01T00:00:00Z", created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  }],
  next_cursor: null, has_more: false,
};
const SETTINGS = { lanes: ["teach", "factory", "kb", "not_fit"], transitions: {} } as unknown as WorkIntakeSettings;

function Location() {
  return <p data-testid="loc">{useLocation().search}</p>;
}

function renderList(entry = "/work-intake/manage") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <ManageList />
        <Location />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  h.caps = ["work_intake.manage"];
  vi.mocked(workIntakeApi.listManage).mockResolvedValue(PAGE);
  vi.mocked(workIntakeApi.settings).mockResolvedValue(SETTINGS);
  vi.mocked(workIntakeApi.exportFile).mockResolvedValue({ blob: new Blob(["x"]), filename: "work-intake-20261201.xlsx" });
});

describe("ManageList", () => {
  it("hiện cột của phiếu và link tới chi tiết quản lý", async () => {
    renderList();
    const link = await screen.findByRole("link", { name: "OS-0007" });
    expect(link.getAttribute("href")).toBe("/work-intake/manage/wi-1");
    expect(screen.getByText("FPT Shop")).toBeTruthy();
    expect(screen.getByRole("cell", { name: "Có thể trùng" })).toBeTruthy();
  });

  it("bộ lọc ghi lên URL và listManage nhận đúng bộ lọc", async () => {
    renderList();
    await screen.findByRole("link", { name: "OS-0007" });
    fireEvent.change(screen.getByLabelText("Trạng thái"), { target: { value: "need_info" } });
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toContain("status=need_info"));
    fireEvent.change(screen.getByLabelText("Làn xử lý"), { target: { value: "teach" } });
    const q = screen.getByLabelText("Tìm theo mã hoặc tiêu đề");
    fireEvent.change(q, { target: { value: "  OS-0007 " } });
    fireEvent.keyDown(q, { key: "Enter" });
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("?status=need_info&lane=teach&q=OS-0007"));
    await waitFor(() => expect(workIntakeApi.listManage).toHaveBeenLastCalledWith(
      expect.objectContaining({ status: "need_info", lane: "teach", q: "OS-0007", cursor: null }),
    ));
  });

  it("URL có sẵn ⇒ bộ lọc ban đầu; giá trị lạ bị bỏ", async () => {
    renderList("/work-intake/manage?dup=strong&workplace_mode=fptshop&status=bogus&tenant_id=t9");
    await screen.findByRole("link", { name: "OS-0007" });
    expect(workIntakeApi.listManage).toHaveBeenCalledWith(
      expect.objectContaining({ dup: "strong", workplace_mode: "fptshop", tenant_id: "t9", status: undefined }),
    );
  });

  it("xuất gọi exportFile với cùng bộ lọc + định dạng rồi lưu tệp", async () => {
    renderList("/work-intake/manage?status=approved&lane=teach");
    await screen.findByRole("link", { name: "OS-0007" });
    fireEvent.change(screen.getByLabelText("Định dạng tệp"), { target: { value: "csv" } });
    fireEvent.click(screen.getByRole("button", { name: /Xuất tệp/ }));
    await waitFor(() => expect(saveExportFile).toHaveBeenCalled());
    expect(workIntakeApi.exportFile).toHaveBeenCalledWith(expect.objectContaining({ status: "approved", lane: "teach", format: "csv" }));
  });

  it("D39: chỉ view_all ⇒ không có điều khiển xuất (xuất là của manage)", async () => {
    h.caps = ["work_intake.view_all"];
    renderList();
    await screen.findByRole("link", { name: "OS-0007" });
    expect(screen.queryByRole("button", { name: /Xuất tệp/ })).toBeNull();
    expect(screen.queryByLabelText("Định dạng tệp")).toBeNull();
  });

  it("422 quá trần ⇒ hiện nguyên văn câu server", async () => {
    vi.mocked(workIntakeApi.exportFile).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: { error: "WORK_INTAKE_EXPORT_TOO_LARGE", detail: "Có 6200 phiếu, vượt trần 5000 dòng." },
    })));
    renderList();
    await screen.findByRole("link", { name: "OS-0007" });
    fireEvent.click(screen.getByRole("button", { name: /Xuất tệp/ }));
    expect((await screen.findByRole("alert")).textContent).toContain("Có 6200 phiếu, vượt trần 5000 dòng.");
    expect(saveExportFile).not.toHaveBeenCalled();
  });

  it("filtersToParams / filtersFromParams khứ hồi", () => {
    const f = { status: "live", lane: "kb", assignee: "u1", dup: "unavailable" } as const;
    expect(filtersFromParams(filtersToParams(f), SETTINGS.lanes)).toEqual({ ...f, tenant_id: undefined, workplace_mode: undefined, q: undefined });
  });
});
