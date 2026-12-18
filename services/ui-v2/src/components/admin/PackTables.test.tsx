/**
 * Test màn "Bảng tra cứu" (factory S1e TD-1976): liệt kê bảng của chuỗi, mở một bảng, sửa ô
 * (chữ + danh sách Label), lưu ⇒ gửi ĐÚNG phiên bản gốc + các dòng đã đổi kiểu đúng; chặn sớm
 * ô số sai; hiện quy trình cần phát hành lại và lỗi backend.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { adminApi, type TenantMeta } from "@/lib/adminApi";
import { PACK_TABLE_EDIT_CAPABILITY, packTablesApi, type PackTableView } from "@/lib/adminPackTablesApi";
import { cellValue } from "@/components/admin/PackTableEditor";
import { AdminReferenceTablesPage } from "@/pages/admin/AdminReferenceTables";

vi.mock("@/lib/adminApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/adminApi")>();
  return { ...actual, adminApi: { adminListTenants: vi.fn() } };
});
vi.mock("@/lib/adminPackTablesApi", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/adminPackTablesApi")>(),
  packTablesApi: { list: vi.fn(), get: vi.fn(), saveVersion: vi.fn(), republish: vi.fn() },
}));

const TENANTS: TenantMeta[] = [
  { slug: "long_chau", display_name: "AgentOS", sub_label: "FRT · Long Châu", logo: "LC", brand_color: "", timezone: "Asia/Ho_Chi_Minh", status: "active", parent_slug: null },
];
const VIEW: PackTableView = {
  tenant_id: "long_chau", name: "ams_conclusions", version: "1.0.0", pack_id: "ams-w3-finance-reconciliation",
  description: "Kết luận → mã PL + Label", content_hash: "h1",
  columns: [{ name: "conclusion", type: "string" }, { name: "rank", type: "integer" }, { name: "labels", type: "array" }],
  rows: [{ conclusion: "pl_data", rank: 1, labels: ["Data_Bravo", "Data_Platform"] }],
  versions: [{ version: "1.0.0", content_hash: "h1", installed_at: null }],
  bound_workflows: [{ workflow_id: "wf_ams_inc_05_1.long_chau", workflow_name: "Không đẩy số phiếu", workflow_status: "published", bound_version: "1.0.0", stale: false }],
};

function renderPage(capabilities: string[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["auth", "me"], { username: "test-editor", capabilities });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/admin/reference-tables"]}><AdminReferenceTablesPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

async function openTable() {
  renderPage(["admin_flags.manage", PACK_TABLE_EDIT_CAPABILITY]);
  fireEvent.click(await screen.findByRole("button", { name: "Mở bảng ams_conclusions" }));
  return screen.findByRole("region", { name: "Bảng ams_conclusions" });
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(adminApi.adminListTenants).mockResolvedValue(TENANTS);
  vi.mocked(packTablesApi.list).mockResolvedValue({ tenant_id: "long_chau", tables: [
    { name: "ams_conclusions", version: "1.0.0", pack_id: VIEW.pack_id, description: VIEW.description, row_count: 1 }] });
  vi.mocked(packTablesApi.get).mockResolvedValue(VIEW);
});

describe("PackTablesPanel", () => {
  it("opens the capability-gated tab for a delegated editor and loads only their tenant", async () => {
    const names = ["ams_title_policy_ict", "ams_title_policy_lc"];
    vi.mocked(packTablesApi.list).mockResolvedValue({
      tenant_id: "long_chau",
      tables: names.map((name) => ({
        name, version: VIEW.version, pack_id: "fixture", description: "", row_count: 1,
      })),
    });
    vi.mocked(packTablesApi.get).mockImplementation(async (_tenantId, name) => ({ ...VIEW, name }));
    renderPage([PACK_TABLE_EDIT_CAPABILITY]);
    expect(screen.getByRole("link", { name: "Bảng tra cứu" }).getAttribute("href")).toBe("/admin/reference-tables");
    for (const name of names) {
      fireEvent.click(await screen.findByRole("button", { name: `Mở bảng ${name}` }));
      expect(await screen.findByRole("region", { name: `Bảng ${name}` })).toBeTruthy();
      expect(packTablesApi.get).toHaveBeenCalledWith("long_chau", name);
    }
    expect(screen.getByText("Chuỗi của bạn: long_chau")).toBeTruthy();
    expect(screen.queryByLabelText("Chuỗi (tenant)")).toBeNull();
    expect(screen.queryByRole("button", { name: "Mở bảng ams_conclusions" })).toBeNull();
    expect(adminApi.adminListTenants).not.toHaveBeenCalled();
    expect(packTablesApi.list).toHaveBeenCalledWith(undefined);
  });

  it("hides the tab and skips the list request for users without access", () => {
    renderPage(["runs.read"]);
    expect(screen.queryByRole("link", { name: "Bảng tra cứu" })).toBeNull();
    expect(packTablesApi.list).not.toHaveBeenCalled();
  });

  it("searches across text columns, combines boolean filters, and saves the full draft", async () => {
    const rows = [
      { conclusion: "Khác", code: "00100", active: false, shop: true },
      { conclusion: "Điều phối", code: "00656", active: true, shop: false },
      { conclusion: "Điều phối ca", code: "00901", active: true, shop: true },
    ];
    const columns: PackTableView["columns"] = [
      { name: "conclusion", type: "string" }, { name: "code", type: "string" },
      { name: "active", type: "boolean" }, { name: "shop", type: "boolean" },
    ];
    vi.mocked(packTablesApi.get).mockResolvedValue({ ...VIEW, columns, rows });
    vi.mocked(packTablesApi.saveVersion).mockResolvedValue({ ...VIEW, columns, rows, version: "1.0.1" });
    const region = within(await openTable());
    const search = region.getByRole("searchbox", { name: "Tìm trong bảng" });
    expect(region.getAllByRole("combobox")).toHaveLength(2);
    fireEvent.change(search, { target: { value: "00656" } });
    expect(region.getAllByRole("textbox")).toHaveLength(2);
    expect(region.getByDisplayValue("Điều phối")).toBeTruthy();
    fireEvent.change(search, { target: { value: "DIEU PHOI" } });
    expect(region.getAllByRole("textbox")).toHaveLength(4);
    fireEvent.change(region.getByLabelText("Lọc theo active"), { target: { value: "off" } });
    expect(region.getByRole("status").textContent).toBe("Không có dòng phù hợp.");
    fireEvent.change(region.getByLabelText("Lọc theo active"), { target: { value: "on" } });
    fireEvent.change(region.getByLabelText("Lọc theo shop"), { target: { value: "off" } });
    expect(region.queryByDisplayValue("00901")).toBeNull();
    const editing = region.getByLabelText("Dòng 2 — conclusion");
    fireEvent.focus(editing);
    fireEvent.change(editing, { target: { value: "Ca mới" } });
    expect(editing).toBe(region.getByDisplayValue("Ca mới"));
    fireEvent.blur(editing);
    expect(region.queryByDisplayValue("Ca mới")).toBeNull();
    fireEvent.click(region.getByRole("button", { name: "Thêm dòng" }));
    fireEvent.change(region.getByLabelText("Dòng 4 — code"), { target: { value: "00700" } });
    expect((search as HTMLInputElement).value).toBe("DIEU PHOI");
    fireEvent.click(region.getByRole("button", { name: "Lưu thành phiên bản mới" }));
    await waitFor(() => expect(packTablesApi.saveVersion).toHaveBeenCalledWith(
      "long_chau", VIEW.name, "1.0.0", [
        rows[0], { ...rows[1], conclusion: "Ca mới" }, rows[2],
        { conclusion: "", code: "00700", active: false, shop: false },
      ],
    ));
  });

  it("lists the tenant's tables and opens one with its bound workflows", async () => {
    const region = await openTable();
    expect(packTablesApi.list).toHaveBeenCalledWith("long_chau");
    expect(packTablesApi.get).toHaveBeenCalledWith("long_chau", "ams_conclusions");
    expect((within(region).getByLabelText("Dòng 1 — labels") as HTMLInputElement).value).toBe("Data_Bravo, Data_Platform");
    expect(within(region).getByText("Không đẩy số phiếu")).toBeTruthy();
    expect(within(region).getByText("Mới nhất")).toBeTruthy();
  });

  it("saves edited cells as typed rows on the version being edited", async () => {
    vi.mocked(packTablesApi.saveVersion).mockResolvedValue({
      ...VIEW, version: "1.0.1", flagged: [{ id: "upg_1", target_id: "wf_ams_inc_05_1.long_chau", from_version: "1.0.0", to_version: "1.0.1" }],
      bound_workflows: [{ ...VIEW.bound_workflows[0], stale: true }],
    });
    const region = await openTable();
    fireEvent.change(within(region).getByLabelText("Dòng 1 — labels"), { target: { value: "Data_Bravo, Data_Platform, BI" } });
    fireEvent.change(within(region).getByLabelText("Dòng 1 — rank"), { target: { value: "2" } });
    fireEvent.click(within(region).getByRole("button", { name: "Lưu thành phiên bản mới" }));
    await waitFor(() => expect(packTablesApi.saveVersion).toHaveBeenCalledWith(
      "long_chau", "ams_conclusions", "1.0.0",
      [{ conclusion: "pl_data", rank: 2, labels: ["Data_Bravo", "Data_Platform", "BI"] }]));
    expect(await screen.findByText(/thành phiên bản 1\.0\.1\. 1 quy trình được đánh dấu cần phát hành lại\./)).toBeTruthy();
    expect(await screen.findByText("Cần phát hành lại")).toBeTruthy();
  });

  it("blocks a wrongly typed number before calling the server", async () => {
    const region = await openTable();
    fireEvent.change(within(region).getByLabelText("Dòng 1 — rank"), { target: { value: "1.5" } });
    fireEvent.click(within(region).getByRole("button", { name: "Lưu thành phiên bản mới" }));
    expect((await within(region).findByRole("alert")).textContent).toBe("Dòng 1, cột “rank”: cần số nguyên.");
    expect(packTablesApi.saveVersion).not.toHaveBeenCalled();
  });

  it("shows the backend refusal (nothing saved)", async () => {
    vi.mocked(packTablesApi.saveVersion).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      detail: "Chưa lưu: table 'ams_conclusions' is at 1.0.1.", resolution: { detail: "Tải lại bảng." } })));
    const region = await openTable();
    fireEvent.change(within(region).getByLabelText("Dòng 1 — conclusion"), { target: { value: "pl_pl1" } });
    fireEvent.click(within(region).getByRole("button", { name: "Lưu thành phiên bản mới" }));
    expect(await screen.findByText(/Chưa lưu: table 'ams_conclusions' is at 1\.0\.1\./)).toBeTruthy();
  });
});

describe("Phát hành lại với bảng mới nhất", () => {
  const STALE: PackTableView = { ...VIEW, version: "1.0.1", bound_workflows: [{ ...VIEW.bound_workflows[0], stale: true }] };
  const BUTTON = "Phát hành lại Không đẩy số phiếu với bảng mới nhất";

  it("is offered only for a workflow bound to an older version", async () => {
    const region = await openTable();
    expect(within(region).queryByRole("button", { name: BUTTON })).toBeNull();
  });

  it("re-publishes the flagged workflow and reports the new version", async () => {
    vi.mocked(packTablesApi.get).mockResolvedValue(STALE);
    vi.mocked(packTablesApi.republish).mockResolvedValue({
      workflow_id: "wf_ams_inc_05_1.long_chau", status: "published", version: "1.1.0", version_id: "wfv_1",
      changed: [{ name: "ams_conclusions", from_version: "1.0.0", to_version: "1.0.1" }] });
    const region = await openTable();
    fireEvent.click(within(region).getByRole("button", { name: BUTTON }));
    await waitFor(() => expect(packTablesApi.republish).toHaveBeenCalledWith("wf_ams_inc_05_1.long_chau"));
    expect(packTablesApi.republish).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Đã phát hành lại quy trình wf_ams_inc_05_1.long_chau thành phiên bản 1.1.0 với bảng mới nhất.")).toBeTruthy();
  });

  it("shows the publish gate's reason when it refuses", async () => {
    vi.mocked(packTablesApi.get).mockResolvedValue(STALE);
    vi.mocked(packTablesApi.republish).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      detail: "Chưa phát hành lại (mcp_binding): bước s01 chưa gắn mã truy cập", resolution: { detail: "Quy trình giữ nguyên trạng thái cũ." } })));
    const region = await openTable();
    fireEvent.click(within(region).getByRole("button", { name: BUTTON }));
    expect(await screen.findByText(/Chưa phát hành lại \(mcp_binding\): bước s01 chưa gắn mã truy cập/)).toBeTruthy();
  });
});

describe("cellValue", () => {
  it("parses a cell by its column type", () => {
    expect(cellValue("array", " a, b ,, ")).toEqual(["a", "b"]);
    expect(cellValue("array", "")).toEqual([]);
    expect(cellValue("account_list", " nguyenvana, tran.b ,, ")).toEqual(["nguyenvana", "tran.b"]);
    expect(cellValue("account_list", "")).toEqual([]);
    expect(cellValue("account_list", "FRT.AMS, Nguyen.A")).toEqual(["frt.ams", "nguyen.a"]);
    expect(cellValue("account_list", "a@fpt.com")).toBeUndefined();
    expect(cellValue("account_list", Array.from({ length: 21 }, (_, i) => `a${i}`).join(","))).toBeUndefined();
    expect(cellValue("number", "1,5")).toBe(1.5);
    expect(cellValue("integer", "x")).toBeUndefined();
    expect(cellValue("number", "")).toBeNull();
    expect(cellValue("boolean", true)).toBe(true);
    expect(cellValue("string", "  PL1.1 ")).toBe("PL1.1");
  });
});
