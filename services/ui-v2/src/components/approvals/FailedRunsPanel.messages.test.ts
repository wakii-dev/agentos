import { describe, expect, it } from "vitest";
import { actionErrorMessage, failedRunSummary } from "@/components/approvals/FailedRunsPanel.messages";
import { ApiError } from "@/lib/http";

const item = (over: Partial<Parameters<typeof failedRunSummary>[0]> = {}) => ({
  summary_code: "schema", summary_step: "s03a_get_order_history",
  summary_tool: "lc-rsa-order-read.getOrderHistory", ...over,
});

describe("failedRunSummary — câu tóm tắt ghép từ MÃ lỗi (R-4)", () => {
  it("ca INC-03.1 (TADS-67321): schema ⇒ bước + công cụ + nguyên nhân", () => {
    expect(failedRunSummary(item())).toBe(
      "Bước s03a_get_order_history gọi lc-rsa-order-read.getOrderHistory: dữ liệu trả về sai lược đồ.",
    );
  });

  it("chỉ có bước ⇒ câu ngắn; không có bước ⇒ câu trần", () => {
    expect(failedRunSummary(item({ summary_tool: null }))).toBe("Bước s03a_get_order_history: dữ liệu trả về sai lược đồ.");
    expect(failedRunSummary(item({ summary_step: null, summary_tool: null }))).toBe("Lỗi: dữ liệu trả về sai lược đồ.");
  });

  it("run_failed ⇒ câu riêng của ca làm, bỏ qua bước/công cụ", () => {
    expect(failedRunSummary(item({ summary_code: "run_failed" })))
      .toBe("Ca làm dừng vì lỗi hệ thống, chưa có kết quả tin cậy.");
  });

  it.each([
    ["timeout", "hệ thống trả lời quá chậm"],
    ["upstream_timeout", "hệ thống trả lời quá chậm"],
    ["upstream_unavailable", "hệ thống tạm thời không dùng được"],
    ["pat_missing", "chưa có PAT dùng được"],
    ["upstream_unauthorized", "chưa đăng nhập hoặc PAT hết hiệu lực"],
    ["sso_relogin", "phiên đăng nhập không còn hiệu lực"],
    ["policy", "lời gọi bị chính sách chặn"],
    ["outcome_unknown", "chưa biết lệnh ghi đã thành công hay chưa"],
  ])("mã %s có câu riêng", (code, phrase) => {
    expect(failedRunSummary(item({ summary_code: code }))).toContain(phrase);
  });

  it("mã chưa có câu riêng ⇒ nêu mã (không bịa nghĩa, không để trống)", () => {
    expect(failedRunSummary(item({ summary_code: "brand_new_code" }))).toContain("lỗi hệ thống (mã brand_new_code)");
  });
});

function problem(status: number, body: unknown): ApiError {
  return new ApiError(status, "x", JSON.stringify(body));
}

describe("actionErrorMessage — lỗi của nút ghi", () => {
  it("problem canonical (có code) ⇒ nguyên lời backend (detail + resolution)", () => {
    const err = problem(409, {
      code: "RESOURCE_CONFLICT", reason: "rerun_refused",
      detail: "Quy trình đích chưa phát hành.", resolution: { detail: "Phát hành lại rồi thử lại." },
    });
    expect(actionErrorMessage(err)).toBe("Quy trình đích chưa phát hành. Phát hành lại rồi thử lại.");
  });

  it("409 ticket_scan_blocked ⇒ câu chỉ đường «Cho quét lại», kể cả khi backend có lời riêng (P2-2)", () => {
    const err = problem(409, {
      code: "RESOURCE_CONFLICT", reason: "ticket_scan_blocked",
      detail: "Ticket này đang dừng quét.", resolution: { detail: "x" },
    });
    expect(actionErrorMessage(err)).toBe(
      "Ticket này đang dừng quét vì một phiếu duyệt của nó đã bị từ chối. Bấm «Cho quét lại» ở phiếu bị từ chối trước, rồi chạy lại.",
    );
    // lý do khác của cùng mã 409 vẫn đi đường cũ
    expect(actionErrorMessage(problem(409, { reason: "failed_run_not_open" })))
      .toBe("Mục này đã được xử lý hoặc đã có lần mới thay thế — danh sách đã được tải lại.");
  });

  it("404 kiểu HTTPException {detail: chuỗi} ⇒ câu của FE, không lộ chữ nội bộ", () => {
    const msg = actionErrorMessage(problem(404, { detail: "failed run not found" }));
    expect(msg).toBe("Không tìm thấy mục này — có thể nó vừa được xử lý.");
  });

  it.each([
    [403, "Anh chị không có quyền làm thao tác này."],
    [409, "Mục này đã được xử lý hoặc đã có lần mới thay thế — danh sách đã được tải lại."],
    [503, "Chưa gửi được yêu cầu chạy lại vì hệ thống điều phối chưa sẵn sàng — thử lại sau ít phút."],
    [500, "Không thực hiện được — vui lòng thử lại."],
  ])("%i không có problem canonical ⇒ câu theo mã trạng thái", (status, text) => {
    expect(actionErrorMessage(problem(status, {}))).toBe(text);
  });

  it("403 của cổng quyền ⇒ câu chung thiếu quyền; lỗi mạng ⇒ câu thử lại", () => {
    const gate = problem(403, { code: "PERMISSION_DENIED", permission: "approvals.failed_runs.act", detail: "x" });
    expect(actionErrorMessage(gate)).toBe("Tài khoản chưa có quyền dùng chức năng này — liên hệ quản trị");
    expect(actionErrorMessage(new TypeError("network"))).toBe("Không thực hiện được — vui lòng thử lại.");
  });
});
