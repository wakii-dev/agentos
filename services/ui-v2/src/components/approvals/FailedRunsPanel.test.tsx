import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FailedRunsPanel } from "@/components/approvals/FailedRunsPanel";
import { failedRunsApi, type FailedRunItem } from "@/lib/failedRunsApi";
import { connectionsPathFor } from "@/lib/approvalActorReadiness";
import { ApiError } from "@/lib/http";

// Giữ hằng khoá query + kiểu thật; chỉ chặn phần mạng.
vi.mock("@/lib/failedRunsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/failedRunsApi")>();
  return { ...actual, failedRunsApi: { list: vi.fn(), detail: vi.fn(), rerun: vi.fn(), resolve: vi.fn() } };
});

const SYSTEM_ROW: FailedRunItem = {
  id: 7, item_key: "TADS-67321", ticket_url: "https://jira.example/browse/TADS-67321",
  workflow_id: "wf_ams_inc_03_1", workflow_name: "Đơn hàng TTOL thành công không đẩy thẳng shop (INC-03.1)",
  run_id: "run_f1", summary_code: "schema", summary_step: "s03a_get_order_history",
  summary_tool: "lc-rsa-order-read.getOrderHistory", hint_code: null, hint_system: null, hint_person: null,
  can_act: true, created_at: "2026-11-20T09:12:00Z", kind: "system",
  rerun_count: 0, last_rerun_at: null, last_rerun_by: null,
};
const PAT_ROW: FailedRunItem = {
  ...SYSTEM_ROW, id: 8, item_key: "TADS-67160", workflow_name: "Điều phối ticket (W1-04)",
  summary_code: "pat_missing", summary_step: "s04", summary_tool: "jira.addComment",
  hint_code: "pat", hint_system: "jira", hint_person: "nv.monitor", can_act: true,
};
const SSO_ROW: FailedRunItem = {
  ...SYSTEM_ROW, id: 9, item_key: "TADS-1", summary_code: "session_expired", summary_step: "s01",
  summary_tool: null, hint_code: "sso", hint_system: "jira", hint_person: null, can_act: false,
};

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><FailedRunsPanel /></MemoryRouter>
    </QueryClientProvider>,
  );
}

function rowOf(key: string): HTMLElement {
  const row = screen.getAllByTestId("failed-run-row").find((el) => el.textContent?.includes(key));
  if (!row) throw new Error(`no row ${key}`);
  return row;
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(failedRunsApi.list).mockResolvedValue([SYSTEM_ROW, PAT_ROW, SSO_ROW]);
});

describe("FailedRunsPanel — dòng lỗi (R-4)", () => {
  it("hiện số lần chạy lại, giờ và người bấm trên dòng chạy lại vẫn chưa qua", async () => {
    vi.mocked(failedRunsApi.list).mockResolvedValue([
      { ...SYSTEM_ROW, rerun_count: 2, last_rerun_at: "2026-12-04T09:12:00", last_rerun_by: "lead.ams" },
      PAT_ROW,
    ]);
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    expect(within(rowOf("TADS-67321")).getByText(
      "Đã chạy lại 2 lần (gần nhất 09:12 04/12, bởi lead.ams) — kết quả vẫn chưa qua",
    )).toBeTruthy();
    expect(within(rowOf("TADS-67160")).queryByText(/Đã chạy lại/)).toBeNull();
  });

  it("mỗi dòng: mã ticket (link Jira), quy trình, câu tóm tắt ghép từ mã lỗi, chip loại lỗi", async () => {
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    const row = rowOf("TADS-67321");
    const link = within(row).getByRole("link", { name: "Mở ticket TADS-67321 trong tab mới" });
    expect(link.getAttribute("href")).toBe("https://jira.example/browse/TADS-67321");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
    expect(link.getAttribute("target")).toBe("_blank");
    expect(row.textContent).toContain("Quy trình: Đơn hàng TTOL thành công không đẩy thẳng shop (INC-03.1)");
    expect(row.textContent).toContain(
      "Bước s03a_get_order_history gọi lc-rsa-order-read.getOrderHistory: dữ liệu trả về sai lược đồ.");
    expect(within(row).getByText("Lỗi hệ thống")).toBeTruthy();
    expect(within(rowOf("TADS-67160")).getByText("Chờ người xử lý")).toBeTruthy();
  });

  it("môi trường chưa cấu hình đường dẫn ticket (ticket_url=null) hoặc scheme lạ ⇒ chỉ hiện mã, không link", async () => {
    vi.mocked(failedRunsApi.list).mockResolvedValue([
      { ...SYSTEM_ROW, ticket_url: null },
      { ...PAT_ROW, ticket_url: "javascript:alert(1)" },
    ]);
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    expect(screen.queryByRole("link", { name: /Mở ticket/ })).toBeNull();
    expect(rowOf("TADS-67321").textContent).toContain("TADS-67321");
  });

  it("danh sách rỗng ⇒ empty state", async () => {
    vi.mocked(failedRunsApi.list).mockResolvedValue([]);
    renderPanel();
    expect(await screen.findByText("Không có lượt chạy nào cần xử lý.")).toBeTruthy();
  });

  it("lỗi tải ⇒ ErrorNote", async () => {
    vi.mocked(failedRunsApi.list).mockRejectedValue(new TypeError("net"));
    renderPanel();
    expect(await screen.findByRole("alert")).toBeTruthy();
  });
});

describe("FailedRunsPanel — hướng dẫn xử lý lỗi chờ người (OQ-2)", () => {
  it("hint_code=pat ⇒ link connectionsPathFor(hint_system) + tên người + tên hệ thống", async () => {
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    const row = rowOf("TADS-67160");
    const link = within(row).getByRole("link", { name: "Kết nối của tôi" });
    expect(link.getAttribute("href")).toBe(connectionsPathFor("jira"));
    expect(link.getAttribute("href")).toBe("/my-connections?system=jira");
    expect(row.textContent).toContain("nv.monitor thêm hoặc cập nhật PAT cho jira ở Kết nối của tôi.");
  });

  it("hint_code=pat không biết hệ thống/người ⇒ câu chung, link về /my-connections", async () => {
    vi.mocked(failedRunsApi.list).mockResolvedValue([{ ...PAT_ROW, hint_system: null, hint_person: null }]);
    renderPanel();
    const row = (await screen.findAllByTestId("failed-run-row"))[0];
    expect(within(row).getByRole("link", { name: "Kết nối của tôi" }).getAttribute("href")).toBe("/my-connections");
    expect(row.textContent).toContain("Thêm hoặc cập nhật PAT cho hệ thống cần dùng ở Kết nối của tôi.");
  });

  it("hint_code=sso ⇒ câu đăng nhập lại, KHÔNG có link Kết nối của tôi", async () => {
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    const row = rowOf("TADS-1");
    expect(row.textContent).toContain("Đăng xuất rồi đăng nhập lại bằng tài khoản công ty.");
    expect(within(row).queryByRole("link", { name: "Kết nối của tôi" })).toBeNull();
  });

  it("hint_code=null ⇒ không có khung hướng dẫn", async () => {
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    const row = rowOf("TADS-67321");
    expect(row.textContent).not.toContain("Đăng xuất");
    expect(row.textContent).not.toContain("PAT");
  });
});

describe("FailedRunsPanel — nút theo can_act (R-5g)", () => {
  it("can_act=true ⇒ Chạy lại + Đã xử lý tay; can_act=false ⇒ chỉ Chi tiết", async () => {
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    const acting = rowOf("TADS-67321");
    expect(within(acting).getByRole("button", { name: "Chạy lại ticket TADS-67321" })).toBeTruthy();
    expect(within(acting).getByRole("button", { name: "Đánh dấu ticket TADS-67321 đã xử lý tay" })).toBeTruthy();
    expect(within(acting).getByRole("button", { name: "Xem chi tiết lỗi của ticket TADS-67321" })).toBeTruthy();

    const viewOnly = rowOf("TADS-1");
    expect(within(viewOnly).getByRole("button", { name: "Xem chi tiết lỗi của ticket TADS-1" })).toBeTruthy();
    expect(within(viewOnly).queryByRole("button", { name: /Chạy lại/ })).toBeNull();
    expect(within(viewOnly).queryByRole("button", { name: /xử lý tay/ })).toBeNull();
  });
});

describe("FailedRunsPanel — Chạy lại", () => {
  it("bấm ⇒ POST rerun đúng id, báo thành công, đọc lại danh sách", async () => {
    vi.mocked(failedRunsApi.rerun).mockResolvedValue({ id: 7, status: "rerun_requested", rerun_run_id: "run_9" });
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    vi.mocked(failedRunsApi.list).mockResolvedValue([PAT_ROW]);
    fireEvent.click(within(rowOf("TADS-67321")).getByRole("button", { name: "Chạy lại ticket TADS-67321" }));
    await waitFor(() => expect(failedRunsApi.rerun).toHaveBeenCalledWith(7));
    expect((await screen.findByRole("status")).textContent).toContain("Đã yêu cầu chạy lại ticket TADS-67321.");
    await waitFor(() => expect(screen.queryByText("TADS-67321")).toBeNull());
    expect(failedRunsApi.list).toHaveBeenCalledTimes(2);
  });

  it("409 (dòng không còn mở) ⇒ hiện lỗi + đọc lại danh sách", async () => {
    vi.mocked(failedRunsApi.rerun).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      code: "RESOURCE_CONFLICT", reason: "failed_run_not_open", status: "rerun_requested",
      detail: "Lượt chạy lỗi này đã được xử lý hoặc đã có lượt mới thay thế.",
      resolution: { detail: "Tải lại danh sách Chạy lỗi." },
    })));
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    fireEvent.click(within(rowOf("TADS-67321")).getByRole("button", { name: "Chạy lại ticket TADS-67321" }));
    expect((await screen.findByRole("alert")).textContent)
      .toContain("Lượt chạy lỗi này đã được xử lý hoặc đã có lượt mới thay thế. Tải lại danh sách Chạy lỗi.");
    await waitFor(() => expect(failedRunsApi.list).toHaveBeenCalledTimes(2));
  });

  it("503 không có thân canonical ⇒ câu hệ thống điều phối chưa sẵn sàng; dòng vẫn còn", async () => {
    vi.mocked(failedRunsApi.rerun).mockRejectedValue(new ApiError(503, "Unavailable", "{}"));
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    fireEvent.click(within(rowOf("TADS-67321")).getByRole("button", { name: "Chạy lại ticket TADS-67321" }));
    expect((await screen.findByRole("alert")).textContent).toContain("hệ thống điều phối chưa sẵn sàng");
    expect(screen.getByText("TADS-67321")).toBeTruthy();
  });
});

describe("FailedRunsPanel — hộp con", () => {
  it("Chi tiết mở hộp chi tiết của đúng dòng", async () => {
    vi.mocked(failedRunsApi.detail).mockResolvedValue({
      ...SYSTEM_ROW, status: "open", run_status: "failed", faults: [], run_error: null, history: [],
      read_results: [], read_results_cut: false, held_writes: [], held_writes_cut: false,
    });
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    fireEvent.click(within(rowOf("TADS-67321")).getByRole("button", { name: "Xem chi tiết lỗi của ticket TADS-67321" }));
    expect(await screen.findByRole("dialog", { name: "Chi tiết lỗi — TADS-67321" })).toBeTruthy();
    expect(failedRunsApi.detail).toHaveBeenCalledWith(7);
  });

  it("Đã xử lý tay mở hộp ghi chú; lưu xong ⇒ đóng hộp + báo + dòng biến khỏi danh sách", async () => {
    vi.mocked(failedRunsApi.resolve).mockResolvedValue({
      id: 7, status: "resolved_manual", closed_by: "lead", closed_at: "2026-11-20T10:00:00Z",
    });
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    vi.mocked(failedRunsApi.list).mockResolvedValue([PAT_ROW]);
    fireEvent.click(within(rowOf("TADS-67321")).getByRole("button", { name: "Đánh dấu ticket TADS-67321 đã xử lý tay" }));
    fireEvent.change(await screen.findByRole("textbox", { name: /^Ghi chú/ }), { target: { value: "Đã xử lý trên Jira" } });
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận đã xử lý" }));
    await waitFor(() => expect(failedRunsApi.resolve).toHaveBeenCalledWith(7, "Đã xử lý trên Jira"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((await screen.findByRole("status")).textContent).toContain("Đã đánh dấu ticket TADS-67321 là đã xử lý tay.");
    await waitFor(() => expect(screen.queryByText("TADS-67321")).toBeNull());
  });
});

describe("FailedRunsPanel — dòng AI chưa chắc (#2489, spec ams-needs-review-queue R-1)", () => {
  const REVIEW_ROW: FailedRunItem = {
    ...SYSTEM_ROW, id: 10, item_key: "TADS-67626", summary_code: "read_unconfirmed",
    summary_step: null, summary_tool: null, kind: "needs_review",
  };

  it("R-B2: ô tìm lọc theo mã ticket (không phân biệt hoa thường), AND với loại, không khớp ⇒ thông báo", async () => {
    vi.mocked(failedRunsApi.list).mockResolvedValue([
      { ...SYSTEM_ROW, id: 1, item_key: "TADS-68502" },
      { ...SYSTEM_ROW, id: 2, item_key: "TADS-68511" },
      { ...REVIEW_ROW, id: 3, item_key: "TADS-68503" },
    ]);
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    const box = screen.getByRole("searchbox", { name: "Tìm theo mã ticket" });
    expect(box.getAttribute("placeholder")).toBe("Mã ticket, ví dụ TADS-123");
    fireEvent.change(box, { target: { value: " tads-6850 " } });
    await waitFor(() => expect(screen.getAllByTestId("failed-run-row")).toHaveLength(2));
    expect(screen.queryByText("TADS-68511")).toBeNull();
    fireEvent.click(screen.getByTestId("failed-kind-needs_review"));
    await waitFor(() => expect(screen.getAllByTestId("failed-run-row")).toHaveLength(1));
    expect(rowOf("TADS-68503")).toBeTruthy();
    fireEvent.change(box, { target: { value: "zzz" } });
    expect(await screen.findByText(/Không có dòng nào khớp/)).toBeTruthy();
    expect(screen.queryAllByTestId("failed-run-row")).toHaveLength(0);
  });

  it("badge AI chưa chắc + câu lý do theo mã ca dừng, vẫn có Chạy lại / Đã xử lý tay", async () => {
    vi.mocked(failedRunsApi.list).mockResolvedValue([SYSTEM_ROW, REVIEW_ROW]);
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    const row = rowOf("TADS-67626");
    expect(within(row).getByText("AI chưa chắc")).toBeTruthy();
    expect(row.textContent).toContain(
      "Quy trình dừng chờ người xem: chưa đọc chắc mã đơn hoặc số tiền trên ảnh.");
    expect(within(row).getByRole("button", { name: "Chạy lại ticket TADS-67626" })).toBeTruthy();
    expect(within(row).getByRole("button", { name: "Đánh dấu ticket TADS-67626 đã xử lý tay" })).toBeTruthy();
  });

  it("bộ lọc loại chỉ giữ dòng đúng loại", async () => {
    vi.mocked(failedRunsApi.list).mockResolvedValue([SYSTEM_ROW, REVIEW_ROW]);
    renderPanel();
    await screen.findAllByTestId("failed-run-row");
    fireEvent.click(screen.getByTestId("failed-kind-needs_review"));
    await waitFor(() => expect(screen.getAllByTestId("failed-run-row")).toHaveLength(1));
    expect(rowOf("TADS-67626")).toBeTruthy();
    fireEvent.click(screen.getByTestId("failed-kind-system"));
    await waitFor(() => expect(screen.getAllByTestId("failed-run-row")[0].textContent).toContain("TADS-67321"));
  });
});
