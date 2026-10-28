import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { kbQuarantineSearch } from "@/lib/kbDocLabels";
import { QuarantineTab } from "@/components/kb/QuarantineTab";
import { kbWorklistApi } from "@/lib/kbWorklistApi";
import type { KbQuarantinePage, KbQuarantinedTable } from "@/lib/kbWorklistApi";

vi.mock("@/lib/kbWorklistApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbWorklistApi")>();
  return {
    ...actual,
    kbWorklistApi: { ...actual.kbWorklistApi, counts: vi.fn(), quarantine: vi.fn() },
  };
});

function tbl(over: Partial<KbQuarantinedTable> = {}): KbQuarantinedTable {
  return {
    id: 42, shared: false, section_id: 118, table_key: "tbl_rate_227",
    title: "Mức công tác phí", measure: "money", unit: "VND", row_count: 7,
    status: "quarantined", quarantine_reason: "duplicate_run", source_hash: "h",
    created_at: "2026-10-20T08:00:00Z", updated_at: "2026-10-20T08:00:00Z", ...over,
  };
}

function page(over: Partial<KbQuarantinePage> = {}): KbQuarantinePage {
  return { items: [tbl()], next_cursor: null, has_more: false, ...over };
}

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{loc.search}</output>;
}

function renderTab(search = "?tab=quarantine") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/kb/admin${search}`]}>
        <QuarantineTab />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.restoreAllMocks());

describe("QuarantineTab — R-27 (b) hàng chờ bảng bị giữ", () => {
  it("hiện bảng + nhãn tiếng Việt của lý do giữ", async () => {
    vi.mocked(kbWorklistApi.quarantine).mockResolvedValue(page({
      items: [
        tbl({ id: 1, title: "Mức công tác phí", table_key: "tbl_rate_227", quarantine_reason: "duplicate_run" }),
        tbl({ id: 2, title: "Phụ cấp", table_key: "tbl_allow_9", quarantine_reason: "measure_not_numeric", measure: null }),
      ],
    }));
    renderTab();

    const table = await screen.findByRole("table", { name: /bị giữ/i });
    expect(within(table).getByText("Mức công tác phí")).toBeTruthy();
    expect(within(table).getByText("tbl_rate_227")).toBeTruthy();
    // Lý do giữ dịch sang tiếng Việt (bảng tra), không in mã máy đọc.
    expect(within(table).getByText("Trùng lần nạp trước")).toBeTruthy();
    expect(within(table).getByText("Giá trị không phải số")).toBeTruthy();
    // measure null ⇒ dấu gạch, không "null".
    expect(within(table).getByText("money")).toBeTruthy();
  });

  it("danh sách rỗng ⇒ EmptyState, không bảng", async () => {
    vi.mocked(kbWorklistApi.quarantine).mockResolvedValue(page({ items: [], has_more: false }));
    renderTab();

    expect(await screen.findByText("Không có bảng nào đang bị giữ")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("có trang kế ⇒ 'Xem thêm' nối trang bằng con trỏ (không page/offset)", async () => {
    vi.mocked(kbWorklistApi.quarantine)
      .mockResolvedValueOnce(page({ items: [tbl({ id: 1 })], next_cursor: "cur2", has_more: true }))
      .mockResolvedValueOnce(page({ items: [tbl({ id: 2, title: "Trang 2" })], next_cursor: null, has_more: false }));
    renderTab();

    const more = await screen.findByRole("button", { name: "Xem thêm" });
    fireEvent.click(more);

    await waitFor(() => expect(screen.getByText("Trang 2")).toBeTruthy());
    // Trang kế xin đúng con trỏ server trả — FE không tự dựng.
    expect(vi.mocked(kbWorklistApi.quarantine)).toHaveBeenLastCalledWith({ cursor: "cur2", document_id: undefined });
  });

  it("lỗi tải ⇒ ErrorNote nhắc quyền kb.admin", async () => {
    vi.mocked(kbWorklistApi.quarantine).mockRejectedValue(new Error("boom"));
    renderTab();

    expect(await screen.findByText(/thiếu quyền kb\.admin/)).toBeTruthy();
  });
});

describe("v2 R-29 / R-37 / R-52 — văn bản chứa bảng + lọc theo văn bản", () => {
  it("mỗi dòng link ngược sang văn bản (tab Văn bản ?doc=) + tên + phòng ban", async () => {
    vi.mocked(kbWorklistApi.quarantine).mockResolvedValue(page({
      items: [tbl({ document_id: 15, document_display_code: "VB-2026-00015", document_title: "Quy định nghỉ phép", department_slug: "human-resources" }),
        tbl({ id: 43, document_id: null, department_slug: null })],
    }));
    renderTab();
    const table = await screen.findByRole("table", { name: /bị giữ/i });

    const link = within(table).getByRole("link", { name: "VB-2026-00015" });
    expect(link.getAttribute("href")).toContain("tab=documents&doc=15");
    expect(within(table).getByText("Quy định nghỉ phép")).toBeTruthy();
    expect(within(table).getByText("Phòng ban: human-resources")).toBeTruthy();
    expect(within(table).getByText("Phòng ban: Chưa phân loại")).toBeTruthy();
  });

  it("?document_id= ⇒ gửi xuống API + dải đang lọc; 'Bỏ lọc' bỏ tham số, giữ tab", async () => {
    vi.mocked(kbWorklistApi.quarantine).mockResolvedValue(page({
      items: [tbl({ document_id: 15, document_display_code: "VB-2026-00015" })],
    }));
    renderTab(kbQuarantineSearch(15));

    expect(await screen.findByText(/Đang xem bảng bị giữ của văn bản VB-2026-00015/)).toBeTruthy();
    expect(vi.mocked(kbWorklistApi.quarantine)).toHaveBeenCalledWith({ cursor: undefined, document_id: 15 });
    fireEvent.click(screen.getByRole("button", { name: "Bỏ lọc" }));

    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("?tab=quarantine"));
    await waitFor(() => expect(vi.mocked(kbWorklistApi.quarantine)).toHaveBeenLastCalledWith({ cursor: undefined, document_id: undefined }));
  });

  it("document_id lạ ⇒ không lọc (không gửi giá trị server sẽ 422)", async () => {
    vi.mocked(kbWorklistApi.quarantine).mockResolvedValue(page());
    renderTab("?tab=quarantine&document_id=abc");
    await screen.findByRole("table", { name: /bị giữ/i });
    expect(vi.mocked(kbWorklistApi.quarantine)).toHaveBeenCalledWith({ cursor: undefined, document_id: undefined });
    expect(screen.queryByRole("button", { name: "Bỏ lọc" })).toBeNull();
  });
});
