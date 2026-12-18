import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalsPage } from "@/pages/Approvals";
import { approvalsApi, type Approval } from "@/lib/approvalsApi";
import { approvalsPageApi } from "@/lib/approvalsPageApi";
import { EMPTY_FILTERS, type ApprovalFacets, type ApprovalFilters } from "@/lib/approvalFilters";
import { deviceWriteApi } from "@/lib/deviceWriteApi";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/http";
import { failedRunsApi, type FailedRunItem } from "@/lib/failedRunsApi";
import type { RunDetail } from "@/lib/types";

// Giữ nguyên nhãn + bộ bóc lỗi thật (muốn test CẢ chúng); chỉ chặn phần mạng.
vi.mock("@/lib/approvalsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalsApi")>();
  return { ...actual, approvalsApi: { list: vi.fn(), decide: vi.fn(), facets: vi.fn(), releaseScanBlock: vi.fn() } };
});

// Tab "Chạy lỗi" (spec approvals-rejected-block-failed-runs): giữ hằng khoá query, chỉ chặn phần mạng.
// approvals-pagination-expiry: tab lịch sử nạp theo trang (`approvalsPageApi.page`).
vi.mock("@/lib/approvalsPageApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalsPageApi")>();
  return { ...actual, approvalsPageApi: { page: vi.fn() } };
});

vi.mock("@/lib/failedRunsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/failedRunsApi")>();
  return { ...actual, failedRunsApi: { list: vi.fn(), detail: vi.fn(), rerun: vi.fn(), resolve: vi.fn() } };
});

// Tên quy trình cho tiêu đề dự phòng (phiếu không có title/summary) — chỉ chặn mạng.
vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: { ...actual.api, getRun: vi.fn() } };
});

// Khu R-13 trên cùng trang (xác nhận gửi biểu mẫu / tự duyệt) có test riêng ở
// `components/devices/*.test.tsx`; ở đây chỉ chặn mạng, trả danh sách rỗng.
vi.mock("@/lib/deviceWriteApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/deviceWriteApi")>();
  return {
    ...actual,
    deviceWriteApi: {
      listConfirmations: vi.fn().mockResolvedValue({ items: [] }),
      decide: vi.fn(),
      listStanding: vi.fn().mockResolvedValue({ items: [], standing_enabled: true }),
      revokeStanding: vi.fn(),
    },
  };
});

const PENDING: Approval = {
  approval_id: "ap_1",
  run_id: "run_7",
  step_id: "finance_approval",
  approver_role: "finance.approver",
  status: "pending",
  created_at: "2026-10-16T08:30:00Z",
  approvals: 1,
  required: 2,
  escalated: true,
  amount: 1250000,
  payload: { title: "Duyệt bảng đối soát tháng 9", risk: "high", summary: "Lệch 3 dòng", submittedBy: "tax.staff" },
};

const FACETS: ApprovalFacets = {
  priorities: ["High", "Low"],
  projects: ["TADS"],
  deciders: ["finance.lead"],
  has_no_priority: false,
  has_no_project: false,
};

/** `url` = địa chỉ trang (tab + bộ lọc nằm trên URL — R-9). */
function renderPage(url = "/approvals") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <ApprovalsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Mở hộp quyết định của phiếu đầu danh sách. */
async function openApproval() {
  fireEvent.click(await screen.findByRole("button", { name: /Mở phiếu duyệt/ }));
  return screen.findByRole("dialog");
}

const REJECT_NOTE = "Khớp quy định nội bộ 2026, đã đối chiếu chứng từ.";

/** Bấm Từ chối ⇒ hộp ghi chú; điền ghi chú hợp lệ (chưa xác nhận). */
async function openRejectBoxWithNote(note = REJECT_NOTE) {
  fireEvent.click(await screen.findByRole("button", { name: "Từ chối" }));
  fireEvent.change(await screen.findByRole("textbox", { name: /^Ghi chú/ }), { target: { value: note } });
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(failedRunsApi.list).mockResolvedValue([]);
  vi.mocked(approvalsApi.list).mockResolvedValue([PENDING]);
  vi.mocked(approvalsPageApi.page).mockResolvedValue({ items: [], next_cursor: null });
  vi.mocked(approvalsApi.facets).mockResolvedValue(FACETS);
  vi.mocked(approvalsApi.decide).mockResolvedValue({ approval_id: "ap_1", status: "approved", terminal: true });
});

describe("ApprovalsPage — đầu trang cố định (spec approval-ux-wave-3 B-1/B-2)", () => {
  it("tiêu đề, ⓘ, tab và bộ lọc ở vùng đầu cố định; danh sách ở vùng cuộn riêng; mô tả nằm trong ⓘ", async () => {
    renderPage();
    const item = await screen.findByText("Duyệt bảng đối soát tháng 9");
    const head = screen.getByTestId("page-frame-head");
    const body = screen.getByTestId("page-frame-body");
    expect(head.contains(screen.getByRole("heading", { name: "Phiếu duyệt", level: 1 }))).toBe(true);
    expect(head.contains(screen.getByRole("tablist"))).toBe(true);
    const info = screen.getByRole("button", { name: "Giới thiệu trang: Phiếu duyệt" });
    expect(head.contains(info)).toBe(true);
    expect(body.contains(item)).toBe(true);
    expect(head.contains(item)).toBe(false);
    expect(screen.queryByText(/Những việc nhân viên số đã làm xong/)).toBeNull();
    fireEvent.click(info);
    expect(screen.getByText(/Những việc nhân viên số đã làm xong/)).toBeTruthy();
  });
});
describe("ApprovalsPage — danh sách", () => {
  it("có khu 'Xác nhận gửi biểu mẫu trên máy' (R-13) và xin các lần đang chờ", async () => {
    renderPage();
    expect(await screen.findByRole("heading", { name: "Xác nhận gửi biểu mẫu trên máy" })).toBeTruthy();
    await waitFor(() =>
      expect(deviceWriteApi.listConfirmations).toHaveBeenCalledWith({ status: "pending", scope: "mine" }));
  });

  it("mặc định mở tab Chờ duyệt và chỉ xin đúng trạng thái đó", async () => {
    renderPage();
    await screen.findByText("Duyệt bảng đối soát tháng 9");
    expect(approvalsApi.list).toHaveBeenCalledWith("pending", EMPTY_FILTERS, "newest");
    expect(screen.getByRole("tab", { name: /Chờ duyệt/ }).getAttribute("aria-selected")).toBe("true");
  });

  it("hiện dấu hiệu quản trị: rủi ro, vượt ngưỡng, tiến độ quorum, người duyệt", async () => {
    renderPage();
    await screen.findByText("Duyệt bảng đối soát tháng 9");
    expect(screen.getByText("Rủi ro cao")).toBeTruthy();
    expect(screen.getAllByText("Vượt ngưỡng").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Đã 1/2 người duyệt").length).toBeGreaterThan(0);
    expect(screen.getByText("Người duyệt Tài chính")).toBeTruthy();
  });

  it("#1658: số đếm trên tab Chờ duyệt đang chọn dùng viên trắng + mực on-ai-action (đủ tương phản trên gradient)", async () => {
    renderPage();
    await screen.findByText("Duyệt bảng đối soát tháng 9");
    const pill = await screen.findByTestId("approvals-pending-count");
    expect(pill.textContent).toBe("1");
    expect(pill.className).toContain("bg-on-ai");
    expect(pill.className).toContain("text-on-ai-action");
    expect(pill.className).not.toContain("text-status-warn");

    // Tab khác được chọn ⇒ nút nền thẻ: giữ cặp warn (đã đạt trên card, #1646).
    fireEvent.click(screen.getByRole("tab", { name: "Tất cả" }));
    const idle = await screen.findByTestId("approvals-pending-count");
    expect(idle.className).toContain("bg-status-warn-bg");
    expect(idle.className).toContain("text-status-warn");
  });

  it("tab Tất cả gọi list KHÔNG kèm status", async () => {
    renderPage();
    await screen.findByText("Duyệt bảng đối soát tháng 9");
    fireEvent.click(screen.getByRole("tab", { name: "Tất cả" }));
    await waitFor(() => expect(approvalsPageApi.page).toHaveBeenCalledWith(
      { status: undefined, states: [], filters: EMPTY_FILTERS, sort: "newest", cursor: null }));
  });

  it("không có phiếu ⇒ nói rõ, không để màn trống", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([]);
    renderPage();
    expect(await screen.findByText("Không có phiếu nào đang chờ bạn duyệt.")).toBeTruthy();
  });

  it("lỗi tải danh sách hiện thông báo tiếng Việt", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(approvalsApi.list).mockRejectedValue(new ApiError(403, "Forbidden", "{}"));
    renderPage();
    expect(await screen.findByText(/chưa có quyền dùng chức năng này/)).toBeTruthy();
  });

  it("#1657: GET 503 (legacy) ⇒ nói không tải được danh sách, KHÔNG nói đã ghi quyết định", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(approvalsApi.list).mockRejectedValue(new ApiError(503, "Service Unavailable", '{"detail":"upstream"}'));
    renderPage();
    expect(await screen.findByText("Không tải được danh sách — vui lòng thử lại.")).toBeTruthy();
    expect(screen.queryByText(/Đã ghi quyết định/)).toBeNull();
  });
});

describe("ApprovalsPage — quyết định", () => {
  it("hộp quyết định không có ô ghi chú; Từ chối mở hộp ghi chú, thiếu / toàn khoảng trắng ⇒ chặn, KHÔNG gọi API (ADR-0104)", async () => {
    renderPage();
    await openApproval();
    expect(screen.queryByRole("textbox", { name: /^Ghi chú/ })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Từ chối" }));
    expect(await screen.findByRole("dialog", { name: "Từ chối phiếu" })).toBeTruthy();
    expect(approvalsApi.decide).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận từ chối" }));
    expect(await screen.findByText(/Từ chối cần ghi chú ít nhất 10 ký tự/)).toBeTruthy();
    expect(screen.queryByText("Nhóm lý do")).toBeNull();
    expect(approvalsApi.decide).not.toHaveBeenCalled();

    // Ghi chú chỉ toàn khoảng trắng cũng không tính là đủ.
    fireEvent.change(screen.getByRole("textbox", { name: /^Ghi chú/ }), { target: { value: "          " } });
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận từ chối" }));
    expect(approvalsApi.decide).not.toHaveBeenCalled();
  });

  it("Huỷ hộp ghi chú ⇒ phiếu vẫn mở, chưa gọi API", async () => {
    renderPage();
    await openApproval();
    fireEvent.click(await screen.findByRole("button", { name: "Từ chối" }));
    fireEvent.click(await screen.findByRole("button", { name: "Huỷ" }));
    expect(screen.queryByRole("dialog", { name: "Từ chối phiếu" })).toBeNull();
    expect(screen.getByRole("dialog", { name: "Duyệt bảng đối soát tháng 9" })).toBeTruthy();
    expect(approvalsApi.decide).not.toHaveBeenCalled();
  });

  it("Đồng ý không ghi chú ⇒ POST decide chỉ có status (không reason_category, không reason_note)", async () => {
    renderPage();
    await openApproval();
    fireEvent.click(await screen.findByRole("button", { name: "Đồng ý duyệt" }));
    await waitFor(() => expect(approvalsApi.decide).toHaveBeenCalledWith("ap_1", { status: "approved" }));
    expect(await screen.findByText("Đã duyệt phiếu.")).toBeTruthy();
  });

  it("từ chối kèm ghi chú ⇒ POST decide gửi status=rejected + reason_note, đóng cả hai hộp, báo đã từ chối", async () => {
    vi.mocked(approvalsApi.decide).mockResolvedValue({ approval_id: "ap_1", status: "rejected", terminal: true });
    renderPage();
    await openApproval();
    await openRejectBoxWithNote();
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận từ chối" }));
    await waitFor(() =>
      expect(approvalsApi.decide).toHaveBeenCalledWith("ap_1", { status: "rejected", reason_note: REJECT_NOTE }),
    );
    expect(await screen.findByText("Đã từ chối phiếu.")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("server lỗi khi từ chối ⇒ hộp ghi chú còn mở, lời lỗi hiện trong hộp đó, chữ đã gõ còn nguyên", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(approvalsApi.decide).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      code: "APPROVAL_CONFLICT", detail: "Phiếu này đã được người khác quyết định.",
    })));
    renderPage();
    await openApproval();
    await openRejectBoxWithNote();
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận từ chối" }));
    const box = await screen.findByRole("dialog", { name: "Từ chối phiếu" });
    expect(await within(box).findByText("Phiếu này đã được người khác quyết định.")).toBeTruthy();
    expect(screen.getAllByText("Phiếu này đã được người khác quyết định.")).toHaveLength(1);
    expect((within(box).getByRole("textbox", { name: /^Ghi chú/ }) as HTMLTextAreaElement).value).toBe(REJECT_NOTE);
    // Gửi lại được: nút không còn khoá sau khi lỗi.
    expect((within(box).getByRole("button", { name: "Xác nhận từ chối" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("CHƯA đủ quorum ⇒ nói còn thiếu bao nhiêu người, KHÔNG báo 'đã duyệt'", async () => {
    vi.mocked(approvalsApi.decide).mockResolvedValue({
      approval_id: "ap_1",
      status: "pending",
      approvals: 1,
      required: 3,
      escalated: false,
    });
    renderPage();
    await openApproval();
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));

    expect(await screen.findByText(/cần thêm 2 người duyệt nữa/)).toBeTruthy();
    expect(screen.queryByText("Đã duyệt phiếu.")).toBeNull();
  });

  it("403 tự duyệt việc của mình ⇒ hiện nguyên lời backend trong hộp quyết định", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(approvalsApi.decide).mockRejectedValue(
      new ApiError(
        403,
        "Forbidden",
        JSON.stringify({
          status: 403,
          code: "APPROVAL_SELF_DECISION",
          detail: "Bạn là người tạo yêu cầu này nên không thể tự duyệt.",
          resolution: { detail: "Nhờ người duyệt khác trong đơn vị xử lý phiếu này." },
          reason: "self_approval_forbidden",
        }),
      ),
    );
    renderPage();
    await openApproval();
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("không thể tự duyệt");
    expect(alert.textContent).toContain("Nhờ người duyệt khác");
    // Hộp quyết định vẫn mở để người dùng đọc được lỗi tại chỗ vừa bấm.
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("phiếu đã xong ⇒ không có nút quyết định, chỉ hiện ai đã quyết định", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([
      { ...PENDING, status: "approved", decided_by: "finance.lead", decided_at: "2026-10-16T09:00:00Z", comment: "OK" },
    ]);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Mở phiếu duyệt/ }));
    expect(await screen.findByRole("dialog")).toBeTruthy();
    expect(within(screen.getByRole("dialog")).getByText(/finance.lead/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Đồng ý duyệt" })).toBeNull();
    expect(screen.queryByRole("textbox", { name: /^Ghi chú/ })).toBeNull();
  });

  it("thẻ phiếu đã xong hiện đúng người quyết định, không hiện vai trò bắt buộc", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([
      { ...PENDING, approval_id: "a1", status: "approved", decided_by: "approver.a" },
      { ...PENDING, approval_id: "a2", status: "rejected", decided_by: "finance.lead" },
      { ...PENDING, approval_id: "a3", status: "approved", decided_by: "system:policy" },
    ]);
    renderPage();
    const list = await screen.findByRole("list", { name: "Danh sách phiếu duyệt" });
    expect(within(list).getByText((_, el) => el?.textContent === "Đã duyệt bởi approver.a")).toBeTruthy();
    expect(within(list).getByText((_, el) => el?.textContent === "Từ chối bởi finance.lead")).toBeTruthy();
    expect(within(list).getByText((_, el) => el?.textContent === "Đã duyệt bởi Hệ thống")).toBeTruthy();
    expect(within(list).queryByText(/Người duyệt:/)).toBeNull();
  });

  it("phiếu đã huỷ (#2111): nhãn Đã huỷ, không nói 'Đã duyệt bởi' hệ thống", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([
      { ...PENDING, approval_id: "a9", status: "cancelled", decided_by: "system:run_ended" },
    ]);
    renderPage();
    const list = await screen.findByRole("list", { name: "Danh sách phiếu duyệt" });
    expect(within(list).getByText("Đã huỷ")).toBeTruthy();
    expect(within(list).queryByText(/Đã duyệt bởi|Từ chối bởi/)).toBeNull();
  });

  it("thiếu quyền approvals.decide ⇒ cảnh báo rõ, vẫn xem được danh sách", async () => {
    const cap = await import("@/lib/useCapability");
    vi.spyOn(cap, "useCapability").mockReturnValue({ allowed: false, resolved: true, loading: false });
    renderPage();
    expect(await screen.findByText(/chưa được cấp quyền quyết định phiếu duyệt/)).toBeTruthy();
    // Cảnh báo render ngay, danh sách tới sau một nhịp ⇒ phải CHỜ dữ liệu.
    expect(await screen.findByText("Duyệt bảng đối soát tháng 9")).toBeTruthy();
  });
});

describe("ApprovalsPage — lần gửi ra hãng ngoài (mcp-external-gateway R-6/R-7)", () => {
  const EXTERNAL: Approval = {
    ...PENDING,
    payload: {
      ...PENDING.payload,
      egress_bindings: [
        {
          step_id: "reply",
          server: "SAMPLE-social",
          tool: "reply_comment",
          content_hash: "feedc0ffee0123456789",
          external_content: true,
          audience: "public",
          arguments: { message: "<script>alert(1)</script> cảm ơn" },
        },
      ],
    },
  };

  it("dòng danh sách + hộp quyết định hiện cờ 'Nội dung từ bên ngoài' và đúng nội dung sẽ gửi", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([EXTERNAL]);
    renderPage();
    await screen.findByText("Duyệt bảng đối soát tháng 9");
    // Cờ ngay trên dòng danh sách (trước khi mở phiếu).
    expect(screen.getAllByText("Nội dung từ bên ngoài")).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: /Mở phiếu duyệt/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "Nội dung sẽ gửi ra hãng ngoài" })).toBeTruthy();
    expect(within(dialog).getByText("SAMPLE-social.reply_comment")).toBeTruthy();
    expect(within(dialog).getByText("Công khai")).toBeTruthy();
    expect(within(dialog).getByText("<script>alert(1)</script> cảm ơn")).toBeTruthy();
    expect(within(dialog).getByText("Nội dung từ bên ngoài")).toBeTruthy();
    expect(within(dialog).getByText("feedc0ffee01")).toBeTruthy();
  });

  it("phiếu không có egress_bindings ⇒ hiện như trước, không có khối gửi ra ngoài", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Mở phiếu duyệt/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Lệch 3 dòng")).toBeTruthy();
    expect(within(dialog).queryByText("Nội dung sẽ gửi ra hãng ngoài")).toBeNull();
    expect(screen.queryByText("Nội dung từ bên ngoài")).toBeNull();
  });
});

describe("ApprovalsPage — tiêu đề phiếu không tự đặt tên (R-13)", () => {
  const BARE: Approval = { ...PENDING, approval_id: "ap_bare", step_id: "s03_approval", payload: {} };
  const RUN = { run_id: "run_7", workflow_name: "Cấp quyền Jira", steps: [], artifacts: [] } as unknown as RunDetail;

  it("có summary ⇒ dùng summary làm tiêu đề, không lặp lại trong hộp", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([{ ...BARE, payload: { summary: "Cấp quyền cho 90001" } }]);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Mở phiếu duyệt: Cấp quyền cho 90001" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getAllByText("Cấp quyền cho 90001")).toHaveLength(1);
    expect(api.getRun).not.toHaveBeenCalled();
  });

  it("không title/summary ⇒ tên quy trình + '— cần anh/chị duyệt', không bao giờ mã bước", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([BARE]);
    vi.mocked(api.getRun).mockResolvedValue(RUN);
    renderPage();
    expect(await screen.findByText("Cấp quyền Jira — cần anh/chị duyệt")).toBeTruthy();
    expect(api.getRun).toHaveBeenCalledWith("run_7");
    expect(screen.queryByText(/S03|s03_approval/)).toBeNull();
  });

  it("không đọc được ca làm ⇒ câu chung, không mã bước", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([BARE]);
    vi.mocked(api.getRun).mockRejectedValue(new Error("403"));
    renderPage();
    expect(await screen.findByText("Một ca làm cần anh/chị duyệt")).toBeTruthy();
    await waitFor(() => expect(api.getRun).toHaveBeenCalled());
    expect(screen.queryByText(/S03|s03_approval/)).toBeNull();
  });
});

describe("Phiếu duyệt — sửa trước khi duyệt (access-request-chat-self-service R-10)", () => {
  const EDITABLE = {
    ...PENDING, approvals: 0, required: 1,
    editable_inputs: [{ name: "jira_project", type: "text", label: "Project Jira", required: false, value: "TADS" }],
  } as Approval;

  it("ô đã sửa đi vào thân decide; 422 theo ô hiện dưới đúng ô", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([EDITABLE]);
    vi.mocked(approvalsApi.decide).mockRejectedValueOnce(new ApiError(422, "Unprocessable",
      JSON.stringify({ detail: { error: "VALIDATION_ERROR", fields: { jira_project: "Không có project «NOPE» trên Jira." } } })));
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Mở phiếu duyệt/ }));
    fireEvent.change(await screen.findByLabelText("Project Jira"), { target: { value: "NOPE" } });
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));
    await waitFor(() => expect(approvalsApi.decide).toHaveBeenCalledWith("ap_1", {
      status: "approved", amendments: { jira_project: "NOPE" },
    }));
    expect(await screen.findByText("Không có project «NOPE» trên Jira.")).toBeTruthy();
  });
});

describe("ApprovalsPage — phiếu chỉ xem (R-21, can_decide=false)", () => {
  it("dòng danh sách có huy hiệu 'Chỉ xem'; phiếu khác không có", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([
      { ...PENDING, approval_id: "ap_ro", can_decide: false,
        decide_blocked_reason: "Người duyệt là trưởng nhóm." } as Approval,
    ]);
    renderPage();
    expect(await screen.findByText("Chỉ xem")).toBeTruthy();
  });

  it("phiếu can_decide vắng ⇒ không có huy hiệu 'Chỉ xem'", async () => {
    renderPage();
    // Chờ danh sách render qua nút mở phiếu, rồi mới khẳng định không có huy hiệu.
    await screen.findByRole("button", { name: /Mở phiếu duyệt/ });
    expect(screen.queryByText("Chỉ xem")).toBeNull();
  });
});

describe("ApprovalsPage — người phụ trách chưa đăng ký PAT (#2156)", () => {
  const WAITING = {
    ...PENDING,
    actor_readiness: { ready: false, missing: [{ actor: "giamsat.mau", system: "jira", system_label: "Jira" }] },
  } as Approval;

  it("409 APPROVAL_ACTOR_NOT_READY ⇒ đọc lại danh sách, hộp đang mở hiện khung vàng + khoá Đồng ý", async () => {
    vi.mocked(approvalsApi.decide).mockImplementation(async () => {
      vi.mocked(approvalsApi.list).mockResolvedValue([WAITING]);  // server giờ báo chưa sẵn sàng
      throw new ApiError(409, "Conflict", JSON.stringify({
        status: 409, code: "APPROVAL_ACTOR_NOT_READY", reason: "actor_not_ready",
        detail: "Chưa duyệt được: người đứng tên các lần ghi chưa đăng ký PAT kèm đồng ý tự động ghi — giamsat.mau (Jira).",
      }));
    });
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Mở phiếu duyệt/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Đồng ý duyệt" }));
    const box = await screen.findByTestId("actor-readiness");
    expect(box.textContent).toContain("giamsat.mau");
    expect((screen.getByRole("button", { name: "Đồng ý duyệt" }) as HTMLButtonElement).disabled).toBe(true);
    expect(within(screen.getByRole("dialog")).getByText(/Chưa duyệt được: người đứng tên/)).toBeTruthy();
  });

  it("dòng chờ PAT có huy hiệu vàng; mở phiếu thì nút Đồng ý bị khoá", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([WAITING]);
    renderPage();
    expect(await screen.findByText("Chờ người phụ trách đăng ký PAT")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Mở phiếu duyệt/ }));
    expect((await screen.findByRole("button", { name: "Đồng ý duyệt" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("ApprovalsPage — bộ lọc + tìm kiếm (spec approvals-filter)", () => {
  const SECOND: Approval = { ...PENDING, approval_id: "ap_2", payload: { ...PENDING.payload, title: "Phiếu thứ hai" } };
  /** Các lần gọi `list` có kèm bộ lọc (lần đếm badge chỉ truyền status). */
  const filteredCalls = (pick: (f: ApprovalFilters) => boolean = () => true) =>
    vi.mocked(approvalsApi.list).mock.calls.filter(([, f]) => f !== undefined && pick(f));

  it("gõ ô tìm ⇒ đúng MỘT lần gọi list kèm q sau debounce, không gọi theo từng phím (R-10)", async () => {
    renderPage();
    await screen.findByText("Duyệt bảng đối soát tháng 9");
    const box = screen.getByRole("searchbox", { name: "Tìm phiếu theo mã ticket" });
    fireEvent.change(box, { target: { value: "tads-1" } });
    fireEvent.change(box, { target: { value: "tads-12" } });
    await waitFor(() =>
      expect(approvalsApi.list).toHaveBeenCalledWith("pending", { ...EMPTY_FILTERS, q: "tads-12" }, "newest"));
    expect(filteredCalls((f) => f.q !== "")).toHaveLength(1);
  });

  it("facets theo tab; chọn một option ⇒ đúng 1 lần gọi list kèm bộ lọc và menu KHÔNG bị đóng/dựng lại", async () => {
    renderPage();
    await waitFor(() => expect(approvalsApi.facets).toHaveBeenCalledWith("pending"));
    fireEvent.click(await screen.findByRole("button", { name: "Priority" }));
    const dialog = await screen.findByRole("dialog", { name: "Priority" });
    fireEvent.click(await within(dialog).findByRole("checkbox", { name: "High" }));
    await waitFor(() =>
      expect(approvalsApi.list).toHaveBeenCalledWith("pending", { ...EMPTY_FILTERS, priority: ["High"] }, "newest"));
    expect(filteredCalls((f) => f.priority.length > 0)).toHaveLength(1);
    expect(screen.getByRole("dialog", { name: "Priority" })).toBe(dialog);
    expect(screen.queryByRole("button", { name: /^(Áp dụng|Xong)$/ })).toBeNull();

    fireEvent.click(screen.getByRole("tab", { name: "Tất cả" }));
    await waitFor(() => expect(approvalsApi.facets).toHaveBeenCalledWith(undefined));
  });

  it("badge Chờ duyệt luôn là số CHƯA lọc, dù danh sách đang lọc (R-10)", async () => {
    vi.mocked(approvalsApi.list).mockImplementation(async (_status, filters) =>
      filters ? [PENDING] : [PENDING, SECOND]);
    renderPage("/approvals?priority=High");
    expect((await screen.findByTestId("approvals-pending-count")).textContent).toBe("2");
    expect(await screen.findAllByRole("button", { name: /Mở phiếu duyệt/ })).toHaveLength(1);
  });

  it("đọc tab + bộ lọc từ URL (?tab=approved&priority=High) và gọi list đúng tham số (R-9)", async () => {
    renderPage("/approvals?tab=approved&priority=High");
    await waitFor(() =>
      expect(approvalsPageApi.page).toHaveBeenCalledWith({ status: "approved", states: [],
        filters: { ...EMPTY_FILTERS, priority: ["High"] }, sort: "newest", cursor: null }));
    expect(screen.getByRole("tab", { name: "Đã duyệt" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByRole("button", { name: "Gỡ bộ lọc Priority: High" })).toBeTruthy();
    expect(approvalsApi.facets).toHaveBeenCalledWith("approved");
  });

  it("đổi tab giữ bộ lọc dùng chung", async () => {
    renderPage("/approvals?priority=High");
    await screen.findByText("Duyệt bảng đối soát tháng 9");
    fireEvent.click(screen.getByRole("tab", { name: "Tất cả" }));
    await waitFor(() =>
      expect(approvalsPageApi.page).toHaveBeenCalledWith({ status: undefined, states: [],
        filters: { ...EMPTY_FILTERS, priority: ["High"] }, sort: "newest", cursor: null }));
    expect(screen.getByRole("button", { name: "Gỡ bộ lọc Priority: High" })).toBeTruthy();
  });

  it("lọc ra 0 phiếu ⇒ empty state riêng + '0 phiếu', chỉ MỘT nút 'Xoá lọc' (ở thanh) trả lại danh sách (R-8)", async () => {
    vi.mocked(approvalsApi.list).mockImplementation(async (_status, filters) =>
      filters?.priority.length ? [] : [PENDING]);
    renderPage("/approvals?priority=High");
    expect(await screen.findByText("Không có phiếu nào khớp bộ lọc.")).toBeTruthy();
    expect(screen.queryByText("Không có phiếu nào đang chờ bạn duyệt.")).toBeNull();
    expect(screen.getByText("0 phiếu")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /Xoá (bộ )?lọc/ })).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Xoá lọc" }));
    expect(await screen.findByText("Duyệt bảng đối soát tháng 9")).toBeTruthy();
    expect(screen.queryByText("Không có phiếu nào khớp bộ lọc.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Gỡ bộ lọc Priority: High" })).toBeNull();
  });

  it("khoảng ngày Từ > Đến ⇒ báo lỗi và KHÔNG gọi list kèm bộ lọc (R-3)", async () => {
    renderPage("/approvals?from=2026-11-10&to=2026-11-01");
    expect(await screen.findByText(/“Từ ngày” phải trước hoặc bằng/)).toBeTruthy();
    await waitFor(() => expect(approvalsApi.list).toHaveBeenCalledWith("pending")); // chỉ lần đếm badge
    expect(filteredCalls()).toHaveLength(0);
    expect(screen.queryByText("Không có phiếu nào khớp bộ lọc.")).toBeNull();
    expect(screen.getByRole("status", { name: "" }).textContent).toBe(""); // dòng đếm có sẵn nhưng không hiện số
  });

  it("dòng 'N phiếu' = số phiếu của tab sau lọc; vùng live có sẵn trong DOM từ đầu; badge không đổi", async () => {
    vi.mocked(approvalsApi.list).mockImplementation(async (_status, filters) =>
      filters ? [PENDING, SECOND] : [PENDING, SECOND, { ...SECOND, approval_id: "ap_3" }]);
    renderPage();
    expect(screen.getAllByRole("status").length).toBeGreaterThan(0); // trước khi có dữ liệu
    expect(await screen.findByText("2 phiếu")).toBeTruthy();
    expect((await screen.findByTestId("approvals-pending-count")).textContent).toBe("3");
  });

  it("đổi Sắp xếp ⇒ đúng 1 lần gọi list(…, 'oldest'), URL có sort=oldest; về Mới nhất ⇒ bỏ khỏi URL; badge không gửi sort", async () => {
    renderPage();
    await screen.findByText("Duyệt bảng đối soát tháng 9");
    fireEvent.click(screen.getByRole("button", { name: "Sắp xếp: Mới nhất" }));
    fireEvent.click(screen.getByRole("radio", { name: "Cũ nhất" }));
    await waitFor(() => expect(approvalsApi.list).toHaveBeenCalledWith("pending", EMPTY_FILTERS, "oldest"));
    expect(vi.mocked(approvalsApi.list).mock.calls.filter(([, , s]) => s === "oldest")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Sắp xếp: Cũ nhất" })).toBeTruthy();
    // lần đếm badge không truyền filters/sort (ChatApprovalCard dùng chung khoá này)
    expect(approvalsApi.list).toHaveBeenCalledWith("pending");
    fireEvent.click(screen.getByRole("radio", { name: "Mới nhất" }));
    expect(await screen.findByRole("button", { name: "Sắp xếp: Mới nhất" })).toBeTruthy();
  });

  it("?sort=oldest được đọc từ URL; Xoá lọc và đổi tab KHÔNG đặt lại Sắp xếp", async () => {
    renderPage("/approvals?priority=High&sort=oldest");
    await waitFor(() =>
      expect(approvalsApi.list).toHaveBeenCalledWith("pending", { ...EMPTY_FILTERS, priority: ["High"] }, "oldest"));
    fireEvent.click(screen.getByRole("button", { name: "Xoá lọc" }));
    await waitFor(() => expect(approvalsApi.list).toHaveBeenCalledWith("pending", EMPTY_FILTERS, "oldest"));
    fireEvent.click(screen.getByRole("tab", { name: "Tất cả" }));
    await waitFor(() => expect(approvalsPageApi.page).toHaveBeenCalledWith(
      { status: undefined, states: [], filters: EMPTY_FILTERS, sort: "oldest", cursor: null }));
  });

  it("gỡ một chip ⇒ chỉ giá trị đó mất, lọc khác + sort giữ, đúng 1 lần gọi list mới", async () => {
    renderPage("/approvals?priority=High,Low&sort=oldest");
    await waitFor(() =>
      expect(approvalsApi.list).toHaveBeenCalledWith("pending", { ...EMPTY_FILTERS, priority: ["High", "Low"] }, "oldest"));
    fireEvent.click(screen.getByRole("button", { name: "Gỡ bộ lọc Priority: High" }));
    await waitFor(() =>
      expect(approvalsApi.list).toHaveBeenCalledWith("pending", { ...EMPTY_FILTERS, priority: ["Low"] }, "oldest"));
    expect(filteredCalls((f) => f.priority.length === 1)).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Gỡ bộ lọc Priority: High" })).toBeNull();
  });

  it("hàng chip đứng giữa thanh lọc và dòng 'N phiếu'", async () => {
    renderPage("/approvals?priority=High");
    const chips = await screen.findByRole("list", { name: "Bộ lọc đang áp dụng" });
    const count = await screen.findByText("1 phiếu");
    expect(chips.compareDocumentPosition(count) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("ApprovalsPage — deep-link ?id= từ thông báo (spec portal-notifications R-3)", () => {
  it("?id=<approval_id> mở sẵn hộp quyết định của đúng phiếu", async () => {
    renderPage("/approvals?id=ap_1");
    expect(await screen.findByRole("button", { name: "Đồng ý duyệt" })).toBeTruthy();
  });

  it("đang ở tab khác mà không thấy phiếu ⇒ chuyển sang Chờ duyệt rồi mở phiếu", async () => {
    vi.mocked(approvalsApi.list).mockImplementation(async (status) => (status === "pending" ? [PENDING] : []));
    renderPage("/approvals?tab=approved&id=ap_1");
    expect(await screen.findByRole("button", { name: "Đồng ý duyệt" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Chờ duyệt/ }).getAttribute("aria-selected")).toBe("true");
  });

  it("id không có trong Chờ duyệt ⇒ không mở hộp nào, danh sách vẫn hiện", async () => {
    renderPage("/approvals?id=ap_missing");
    await screen.findByText("Duyệt bảng đối soát tháng 9");
    expect(screen.queryByRole("button", { name: "Đồng ý duyệt" })).toBeNull();
  });
});

const FAILED: FailedRunItem = {
  id: 7, item_key: "TADS-67321", ticket_url: "https://jira.example/browse/TADS-67321",
  workflow_id: "wf_ams_inc_03_1", workflow_name: "Đơn hàng TTOL thành công không đẩy thẳng shop (INC-03.1)",
  run_id: "run_f1", summary_code: "schema", summary_step: "s03a_get_order_history",
  summary_tool: "lc-rsa-order-read.getOrderHistory", hint_code: null, hint_system: null, hint_person: null,
  can_act: true, created_at: "2026-11-20T09:12:00Z", kind: "system",
};

describe("ApprovalsPage — tab Chạy lỗi (spec approvals-rejected-block-failed-runs R-4)", () => {
  it("R-B1: thứ tự tab Chờ duyệt · Cần xử lý · Đã duyệt · Đã từ chối · Tất cả; tab Cần xử lý hiện số dòng đang mở", async () => {
    vi.mocked(failedRunsApi.list).mockResolvedValue([FAILED, { ...FAILED, id: 8, item_key: "TADS-2" }]);
    renderPage();
    const tabs = (await screen.findAllByRole("tab")).map((el) => el.textContent ?? "");
    expect(tabs).toHaveLength(5);
    ["Chờ duyệt", "Cần xử lý", "Đã duyệt", "Đã từ chối", "Tất cả"].forEach((label, i) => {
      expect(tabs[i].startsWith(label)).toBe(true);
    });
    expect((await screen.findByTestId("approvals-failed-count")).textContent).toBe("2");
  });

  it("danh sách rỗng ⇒ không có viên đếm", async () => {
    renderPage();
    await screen.findByText("Duyệt bảng đối soát tháng 9");
    await waitFor(() => expect(failedRunsApi.list).toHaveBeenCalled());
    expect(screen.queryByTestId("approvals-failed-count")).toBeNull();
  });

  it("?tab=failed mở tab, hiện dòng lỗi, ẩn thanh lọc và KHÔNG gọi list/facets của phiếu", async () => {
    vi.mocked(failedRunsApi.list).mockResolvedValue([FAILED]);
    renderPage("/approvals?tab=failed");
    expect(await screen.findByText("TADS-67321")).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Cần xử lý/ }).getAttribute("aria-selected")).toBe("true");
    expect(screen.queryByRole("button", { name: "Priority" })).toBeNull();
    expect(approvalsApi.list).not.toHaveBeenCalledWith("failed", expect.anything());
    expect(approvalsApi.facets).not.toHaveBeenCalledWith("failed");
    expect(screen.queryByText("Duyệt bảng đối soát tháng 9")).toBeNull();
  });

  it("bấm tab Chạy lỗi rồi quay lại Chờ duyệt: thanh lọc và danh sách phiếu trở lại", async () => {
    renderPage();
    await screen.findByText("Duyệt bảng đối soát tháng 9");
    fireEvent.click(screen.getByRole("tab", { name: /Cần xử lý/ }));
    expect(await screen.findByText("Không có lượt chạy nào cần xử lý.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Priority" })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: /Chờ duyệt/ }));
    expect(await screen.findByText("Duyệt bảng đối soát tháng 9")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Priority" })).toBeTruthy();
  });
});

describe("ApprovalsPage — phân trang + phiếu Đã huỷ (spec approvals-pagination-expiry)", () => {
  it("tab lịch sử hiện 10 phiếu đầu, 'Xem thêm' nạp trang kế bằng cursor", async () => {
    const page = (from: number, n: number) => Array.from({ length: n }, (_, i) =>
      ({ ...PENDING, approval_id: `ap_h${from + i}`, status: "approved", payload: { title: `Phiếu ${from + i}` } }));
    vi.mocked(approvalsPageApi.page).mockImplementation(async ({ cursor }) =>
      cursor ? { items: page(10, 3), next_cursor: null } : { items: page(0, 10), next_cursor: "c1" });
    renderPage("/approvals?tab=approved");
    expect(await screen.findAllByRole("button", { name: /Mở phiếu duyệt/ })).toHaveLength(10);
    fireEvent.click(screen.getByRole("button", { name: "Xem thêm" }));
    await waitFor(() => expect(screen.getAllByRole("button", { name: /Mở phiếu duyệt/ })).toHaveLength(13));
    expect(approvalsPageApi.page).toHaveBeenLastCalledWith(expect.objectContaining({ cursor: "c1" }));
    expect(screen.queryByRole("button", { name: "Xem thêm" })).toBeNull();
  });

  it("lọc Đã huỷ chỉ có ở tab Tất cả và gửi state=cancelled", async () => {
    renderPage("/approvals?tab=approved");
    await waitFor(() => expect(approvalsPageApi.page).toHaveBeenCalled());
    expect(screen.queryByRole("group", { name: "Lọc theo trạng thái" })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Tất cả" }));
    fireEvent.click(await screen.findByRole("button", { name: "Đã huỷ" }));
    await waitFor(() => expect(approvalsPageApi.page).toHaveBeenLastCalledWith(
      expect.objectContaining({ status: undefined, states: ["cancelled"] })));
  });
});
