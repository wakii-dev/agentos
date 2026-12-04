import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FailedRunDetailDialog } from "@/components/approvals/FailedRunDetailDialog";
import { failedRunsApi, type FailedRunDetail, type FailedRunItem } from "@/lib/failedRunsApi";

vi.mock("@/lib/failedRunsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/failedRunsApi")>();
  return { ...actual, failedRunsApi: { list: vi.fn(), detail: vi.fn(), rerun: vi.fn(), resolve: vi.fn() } };
});

const ITEM: FailedRunItem = {
  id: 7, item_key: "TADS-67321", ticket_url: null, workflow_id: "wf_ams_inc_03_1", workflow_name: "INC-03.1",
  run_id: "run_f1", summary_code: "schema", summary_step: "s03a_get_order_history",
  summary_tool: "lc-rsa-order-read.getOrderHistory", hint_code: null, hint_system: null, hint_person: null,
  can_act: true, created_at: "2026-11-20T09:12:00Z", kind: "system",
  rerun_count: 0, last_rerun_at: null, last_rerun_by: null,
};

const COMMENT = "Đơn B-0002 đã thanh toán (isPayment = true).\nĐơn A-0001: chưa tra được.";

const DETAIL: FailedRunDetail = {
  ...ITEM, status: "open", run_status: "degraded", run_error: null,
  faults: [{
    step: "s03a_get_order_history[2]", server: "lc-rsa-order-read", tool: "getOrderHistory",
    reason: "schema", code: "upstream_bad_response", kind: "system", identity_sub: "u1", at: "2026-11-20T09:11:30Z",
  }],
  history: [
    { id: 5, status: "resolved_manual", run_id: "run_old", summary_code: "schema", created_at: "2026-11-19T08:00:00Z",
      closed_at: "2026-11-19T09:00:00Z", closed_by: "lead.ams", close_note: "Đã nhờ đội RSA sửa lược đồ", rerun_run_id: null },
    { id: 4, status: "superseded", run_id: "run_older", summary_code: "http", created_at: "2026-11-18T08:00:00Z",
      closed_at: "2026-11-19T08:00:00Z", closed_by: null, close_note: null, rerun_run_id: null },
  ],
  read_results: [
    { step_id: "s03a_get_order_history[1]", server: "lc-rsa-order-read", tool: "getOrderHistory", status: "succeeded",
      write: false, summary: '{"orderCode": "B-0002", "isPayment": true}', summary_truncated: false,
      at: "2026-11-20T09:11:00Z" },
    { step_id: "s01_transition", server: "jira-write", tool: "jira_transition", status: "succeeded",
      write: true, summary: '{"ok": true}', summary_truncated: false, at: "2026-11-20T09:10:00Z" },
  ],
  read_results_cut: false,
  held_writes: [
    { step_id: "s05_jira_add_comment", kind: "mcp_write", server: "jira-write", tool: "jira_add_comment",
      target_workflow: null, payload_redacted: { issue_key: "TADS-67321", comment_body: COMMENT },
      payload_truncated: false, held_at: "2026-11-20T09:11:40Z" },
    { step_id: "s09_to_w1_04", kind: "handoff", server: null, tool: null, target_workflow: "wf_ams_w1_04",
      payload_redacted: { ticket_note: "Ghi chú cho Monitor" }, payload_truncated: true, held_at: "2026-11-20T09:11:45Z" },
  ],
  held_writes_cut: false,
};

function renderDialog(onClose = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><FailedRunDetailDialog item={ITEM} onClose={onClose} /></MemoryRouter>
    </QueryClientProvider>,
  );
  return onClose;
}

const sectionOf = (heading: string) => screen.getByRole("heading", { name: heading }).closest("section") as HTMLElement;

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(failedRunsApi.detail).mockResolvedValue(DETAIL);
});

describe("FailedRunDetailDialog — chi tiết lỗi (R-4)", () => {
  it("là hộp thoại modal có tên theo mã ticket, đọc đúng dòng", async () => {
    renderDialog();
    const dialog = await screen.findByRole("dialog", { name: "Chi tiết lỗi — TADS-67321" });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(failedRunsApi.detail).toHaveBeenCalledWith(7);
    await screen.findByRole("table");
    expect(within(dialog).queryByText(/Đã chạy lại/)).toBeNull();
  });

  it("hiện thông tin chạy lại chưa qua từ phản hồi chi tiết", async () => {
    vi.mocked(failedRunsApi.detail).mockResolvedValue({
      ...DETAIL, rerun_count: 1, last_rerun_at: "2026-12-04T09:12:00", last_rerun_by: "lead.ams",
    });
    renderDialog();
    expect(await screen.findByText(
      "Đã chạy lại 1 lần (gần nhất 09:12 04/12, bởi lead.ams) — kết quả vẫn chưa qua",
    )).toBeTruthy();
  });

  it("ba khối theo thứ tự: Đã tra được → Lỗi → Hệ thống đã giữ lại (chưa gửi) (#2352)", async () => {
    renderDialog();
    await screen.findByRole("table");
    const headings = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(headings.slice(0, 3)).toEqual(["Đã tra được", "Lỗi", "Hệ thống đã giữ lại (chưa gửi)"]);
  });

  it("bảng lỗi từng bước: bước, server.tool, nhóm lỗi, mã lỗi, lúc", async () => {
    renderDialog();
    const table = await screen.findByRole("table", { name: "Lỗi từng bước" });
    const headers = within(table).getAllByRole("columnheader").map((h) => h.textContent);
    expect(headers).toEqual(["Bước", "Công cụ", "Nhóm lỗi", "Mã lỗi", "Lúc"]);
    const cells = within(table).getAllByRole("cell").map((c) => c.textContent);
    expect(cells.slice(0, 4)).toEqual([
      "s03a_get_order_history[2]", "lc-rsa-order-read.getOrderHistory", "schema", "upstream_bad_response",
    ]);
  });

  it("Đã tra được: bước, công cụ, tóm tắt kết quả; công cụ ghi đã chạy có huy hiệu «Đã gửi ra ngoài»", async () => {
    renderDialog();
    const list = await screen.findByRole("list", { name: "Kết quả các bước đã tra được" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain("s03a_get_order_history[1]");
    expect(items[0].textContent).toContain("lc-rsa-order-read.getOrderHistory");
    expect(items[0].textContent).toContain('{"orderCode": "B-0002", "isPayment": true}');
    expect(items[0].textContent).not.toContain("Đã gửi ra ngoài");
    expect(within(items[1]).getByText("Đã gửi ra ngoài")).toBeTruthy();
  });

  it("Hệ thống đã giữ lại: comment hiện NGUYÊN VĂN (cả xuống dòng) để sao chép; chuyển giao nêu quy trình đích", async () => {
    renderDialog();
    const list = await screen.findByRole("list", { name: "Hệ thống đã giữ lại (chưa gửi)" });
    const [write, hand] = within(list).getAllByRole("listitem");
    expect(within(write).getByText("Bước s05_jira_add_comment — lệnh ghi jira-write.jira_add_comment")).toBeTruthy();
    const blocks = Array.from(write.querySelectorAll("pre")).map((p) => p.textContent);
    expect(blocks).toEqual(["TADS-67321", COMMENT]);
    expect(within(write).getByText("comment_body")).toBeTruthy();
    expect(write.textContent).not.toContain("đã được cắt bớt");
    expect(within(hand).getByText("Bước s09_to_w1_04 — chuyển giao sang quy trình wf_ams_w1_04")).toBeTruthy();
    expect(hand.querySelector("pre")?.textContent).toBe("Ghi chú cho Monitor");
    expect(within(hand).getByText("Nội dung dài nên đã được cắt bớt (đánh dấu «…[đã cắt]»).")).toBeTruthy();
    expect(screen.getByText(/Ca làm gặp lỗi hệ thống nên các lệnh dưới đây chưa được gửi/)).toBeTruthy();
  });

  it("khối vượt giới hạn nói rõ chỉ hiện 50 mục đầu", async () => {
    vi.mocked(failedRunsApi.detail).mockResolvedValue({ ...DETAIL, read_results_cut: true, held_writes_cut: true });
    renderDialog();
    await screen.findByRole("table");
    expect(screen.getAllByText("Chỉ hiện 50 mục đầu tiên.")).toHaveLength(2);
  });

  it("không có gì tra được / giữ lại ⇒ câu trống của từng khối, không dựng danh sách", async () => {
    vi.mocked(failedRunsApi.detail).mockResolvedValue({ ...DETAIL, read_results: [], held_writes: [] });
    renderDialog();
    await screen.findByRole("table");
    expect(within(sectionOf("Đã tra được")).getByText("Ca làm chưa tra được kết quả nào.")).toBeTruthy();
    expect(within(sectionOf("Hệ thống đã giữ lại (chưa gửi)")).getByText("Không có lệnh nào bị giữ lại.")).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Kết quả các bước đã tra được" })).toBeNull();
    expect(screen.queryByRole("list", { name: "Hệ thống đã giữ lại (chưa gửi)" })).toBeNull();
  });

  it("link sang ca làm; câu tóm tắt ghép từ mã", async () => {
    renderDialog();
    const link = await screen.findByRole("link", { name: "Xem ca làm →" });
    expect(link.getAttribute("href")).toBe("/runs/run_f1");
    expect(screen.getByText(
      "Bước s03a_get_order_history gọi lc-rsa-order-read.getOrderHistory: dữ liệu trả về sai lược đồ.")).toBeTruthy();
  });

  it("lịch sử: trạng thái, người đóng, ghi chú; mục chưa có người đóng không in 'bởi'", async () => {
    renderDialog();
    await screen.findByText("Lịch sử của ticket này");
    const items = within(sectionOf("Lịch sử của ticket này")).getAllByRole("listitem");
    expect(items[0].textContent).toContain("Đã xử lý tay");
    expect(items[0].textContent).toContain("bởi lead.ams");
    expect(items[0].textContent).toContain("Đã nhờ đội RSA sửa lược đồ");
    expect(items[1].textContent).toContain("Đã có lần lỗi mới hơn thay thế");
    expect(items[1].textContent).not.toContain("bởi");
  });

  it("không có lỗi bước ⇒ khối Lỗi hiện thông báo của ca làm (nếu có), không dựng bảng", async () => {
    vi.mocked(failedRunsApi.detail).mockResolvedValue({ ...DETAIL, faults: [], run_error: "worker crashed", history: [] });
    renderDialog();
    expect(await screen.findByText("worker crashed")).toBeTruthy();
    expect(within(sectionOf("Lỗi")).getByText("Thông báo của hệ thống")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByText("Chưa có lần xử lý nào trước đó.")).toBeTruthy();
  });

  it("không có lỗi bước và không có run_error ⇒ câu 'không ghi nhận lỗi công cụ'", async () => {
    vi.mocked(failedRunsApi.detail).mockResolvedValue({ ...DETAIL, faults: [], run_error: null });
    renderDialog();
    expect(await screen.findByText("Lần chạy này không ghi nhận lỗi công cụ nào.")).toBeTruthy();
  });

  it("lỗi tải chi tiết ⇒ ErrorNote trong hộp, không bảng", async () => {
    vi.mocked(failedRunsApi.detail).mockRejectedValue(new TypeError("x"));
    renderDialog();
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("nút Đóng và phím Esc đều gọi onClose", async () => {
    const onClose = renderDialog();
    await screen.findByRole("table");
    fireEvent.click(screen.getAllByRole("button", { name: "Đóng" }).pop() as HTMLElement);
    expect(onClose).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});

describe("FailedRunDetailDialog — bảng từng đơn (#2533 R-3)", () => {
  it("hiện bảng kết quả quy trình khai (đơn đã kiểm + đơn cần xử lý tay)", async () => {
    vi.mocked(failedRunsApi.detail).mockResolvedValue({
      ...DETAIL,
      results: [{
        step_id: "s06h_result", title: "Kết quả kiểm từng đơn", status: "succeeded",
        columns: ["orderCode", "check_id"], column_labels: ["Mã đơn", "Kết quả kiểm"],
        rows: [["80202665961794886875008", "paid"], ["80006239781794888242925", "image_read_unconfirmed"]],
        row_count: 2, truncated: false,
      }],
    } as FailedRunDetail);
    renderDialog();
    expect(await screen.findByText("Kết quả kiểm từng đơn")).toBeTruthy();
    expect(screen.getByText("80202665961794886875008")).toBeTruthy();
    expect(screen.getByText("80006239781794888242925")).toBeTruthy();
  });

  it("không có results ⇒ không có bảng", async () => {
    vi.mocked(failedRunsApi.detail).mockResolvedValue(DETAIL);
    renderDialog();
    await screen.findByText("Lỗi từng bước");
    expect(screen.queryByText("Kết quả kiểm từng đơn")).toBeNull();
  });
});
