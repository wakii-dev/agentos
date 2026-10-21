import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqTab } from "@/components/kb/FaqTab";
import { kbApi } from "@/lib/kbApi";
import { kbFaqApi } from "@/lib/kbFaqApi";
import type { KbFaq, KbFaqAction } from "@/lib/kbFaqTypes";

// Giữ nhãn + parse lỗi thật (đó chính là thứ test này đo), chỉ chặn phần gọi mạng.
vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return {
    ...actual,
    kbFaqApi: {
      ...actual.kbFaqApi,
      listFaq: vi.fn(), requestChanges: vi.fn(), restoreFaq: vi.fn(),
      retractFaq: vi.fn(), acknowledgeFaq: vi.fn(), approveFaq: vi.fn(),
      deleteFaq: vi.fn(), getFaq: vi.fn(),
      approvalChain: vi.fn(), approvalQueue: vi.fn(),
    },
  };
});
vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, listCategories: vi.fn(), listDocuments: vi.fn() } };
});

function faq(over: Partial<KbFaq> = {}): KbFaq {
  return {
    id: 12, question: "Nghỉ phép năm được mấy ngày?", answer: "12 ngày mỗi năm.",
    answer_spans: [], paraphrases: [], section_path: "Điều 5", source_document_id: 7,
    section_id: 9, origin: "generated", status: "published", needs_review: false,
    needs_review_reason: null, effective_from: null, effective_to: null,
    published_by: "gate:v3", published_at: null, reject_reason: null, retract_reason: null,
    revision: 1, edited_by: null, edited_at: null, created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-10T00:00:00Z", has_embedding: true, doc_code: "QĐ-2026-311",
    document_title: "Quy định nghỉ phép", document_status: "ready", scope_ids: [3],
    unhelpful_total: 0, allowed_actions: ["edit"], ...over,
  };
}

const ALL_ACTIONS: KbFaqAction[] = [
  "edit", "approve", "request_changes", "retract", "restore", "acknowledge",
];

function renderTab(rows: KbFaq[], statuses?: string[], actions: KbFaqAction[] = ALL_ACTIONS) {
  vi.mocked(kbFaqApi.listFaq).mockResolvedValue({
    faq: rows, retract_threshold: 3, retract_window_days: 30,
    statuses: statuses ?? [
      "candidate", "published", "rejected", "retracted", "archived", "changes_requested",
    ],
    actions,
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FaqTab />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  // Mặc định: tenant CHƯA cấu hình chuỗi duyệt ⇒ hàng chờ R-19 ẩn, nên các test
  // của màn FAQ cũ đo đúng thứ chúng đo trước đây (không đổi hành vi).
  vi.mocked(kbFaqApi.approvalChain).mockResolvedValue({
    stages: [], final_stage_key: "", granularities: ["per_question", "per_document"],
  });
  vi.mocked(kbApi.listCategories).mockResolvedValue({
    categories: [{ id: 1, tenant_id: null, slug: "human-resources", label: "Nhân sự", ord: 10, status: "active" }],
    count: 1, statuses: ["active", "archived"],
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("R-6 (#9) — nhãn trạng thái FAQ theo chữ người duyệt", () => {
  it("candidate = Chờ duyệt · published = Đã duyệt · changes_requested = Yêu cầu chỉnh sửa", async () => {
    renderTab([
      faq({ id: 1, status: "candidate" }),
      faq({ id: 2, status: "published" }),
      faq({ id: 3, status: "rejected" }),
      faq({ id: 4, status: "changes_requested", review_note: "Thiếu mốc 3 ngày làm việc" }),
      faq({ id: 5, status: "retracted" }),
    ]);
    const table = await screen.findByRole("table", { name: /Danh sách FAQ/ });

    expect(within(table).getByText("Chờ duyệt")).toBeTruthy();
    expect(within(table).getByText("Đã duyệt")).toBeTruthy();
    expect(within(table).getByText("Từ chối")).toBeTruthy();
    // "Yêu cầu chỉnh sửa" là CẢ nhãn trạng thái (Badge = <span>) và chữ trên nút,
    // nên khẳng định đúng cái nhãn.
    expect(
      within(table).getAllByText("Yêu cầu chỉnh sửa").some((el) => el.tagName === "SPAN"),
    ).toBe(true);
    expect(within(table).getByText("Đã rút")).toBeTruthy();
  });

  it("ô lọc trạng thái đọc từ vựng của backend, KHÔNG hardcode", async () => {
    // Backend chỉ trả 2 trạng thái ⇒ ô lọc chỉ có 2 (cộng “Mọi trạng thái”).
    renderTab([faq()], ["published", "changes_requested"]);
    const select = await screen.findByLabelText("Trạng thái");

    await waitFor(() => {
      const options = Array.from(select.querySelectorAll("option")).map((o) => o.textContent);
      expect(options).toEqual(["Mọi trạng thái", "Đã duyệt", "Yêu cầu chỉnh sửa"]);
    });
  });

  it("ghi chú của người duyệt hiện ngay trên dòng (người soạn biết sửa gì)", async () => {
    renderTab([faq({ status: "changes_requested", review_note: "Thiếu mốc 3 ngày làm việc" })]);

    expect(await screen.findByText(/Thiếu mốc 3 ngày làm việc/)).toBeTruthy();
  });

  it("“Yêu cầu chỉnh sửa” bắt buộc ghi chú rồi mới gửi", async () => {
    vi.mocked(kbFaqApi.requestChanges).mockResolvedValue(faq({ status: "changes_requested" }));
    renderTab([faq({ allowed_actions: ["edit", "request_changes"] })]);

    fireEvent.click(await screen.findByRole("button", { name: "Yêu cầu chỉnh sửa FAQ #12" }));

    const send = await screen.findByRole("button", { name: "Gửi yêu cầu" });
    expect((send as HTMLButtonElement).disabled).toBe(true);
    expect(kbFaqApi.requestChanges).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(/Cần sửa gì/), { target: { value: "Thiếu mốc 3 ngày" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi yêu cầu" }));

    await waitFor(() => expect(kbFaqApi.requestChanges).toHaveBeenCalledWith(12, "Thiếu mốc 3 ngày"));
  });
});

/**
 * R-25 (wave-4) — các nút của một hàng đến TỪ `allowed_actions` của server. FE
 * render đúng tập đó và KHÔNG suy quyền từ `status`.
 */
describe("R-25 — nút của hàng FAQ render từ allowed_actions của server", () => {
  it("chỉ hiện đúng các nút server cho phép, không thêm nút theo status", async () => {
    // Hàng `published` nhưng server CHỈ cho `edit` ⇒ không có "Gỡ" dù status=published.
    renderTab([faq({ status: "published", allowed_actions: ["edit"] })]);
    const table = await screen.findByRole("table", { name: /Danh sách FAQ/ });

    expect(within(table).getByRole("button", { name: "Sửa FAQ #12" })).toBeTruthy();
    expect(within(table).queryByRole("button", { name: "Gỡ FAQ #12" })).toBeNull();
    expect(within(table).queryByRole("button", { name: "Yêu cầu chỉnh sửa FAQ #12" })).toBeNull();
  });

  it("tập rỗng (người chỉ-đọc / backend cũ không gửi khoá) ⇒ không nút nào", async () => {
    renderTab([faq({ allowed_actions: [] }), faq({ id: 13, allowed_actions: undefined })]);
    const table = await screen.findByRole("table", { name: /Danh sách FAQ/ });

    expect(within(table).queryByRole("button", { name: /FAQ #12/ })).toBeNull();
    expect(within(table).queryByRole("button", { name: /FAQ #13/ })).toBeNull();
  });

  it("“Gỡ” gọi retract khi server cho phép retract", async () => {
    vi.mocked(kbFaqApi.retractFaq).mockResolvedValue(faq());
    renderTab([faq({ status: "published", allowed_actions: ["retract"] })]);

    fireEvent.click(await screen.findByRole("button", { name: "Gỡ FAQ #12" }));

    await waitFor(() => expect(kbFaqApi.retractFaq).toHaveBeenCalledWith(12));
  });

  it("“Duyệt” ngoài chuỗi ⇒ restore (chạy lại cổng); trong chuỗi ⇒ approve", async () => {
    vi.mocked(kbFaqApi.restoreFaq).mockResolvedValue(faq({ status: "published" }));
    // Ngoài chuỗi: approval_stage_id = null.
    renderTab([faq({ id: 12, status: "candidate", approval_stage_id: null, allowed_actions: ["approve"] })]);
    fireEvent.click(await screen.findByRole("button", { name: "Duyệt FAQ #12" }));
    await waitFor(() => expect(kbFaqApi.restoreFaq).toHaveBeenCalledWith(12));

    vi.mocked(kbFaqApi.approveFaq).mockResolvedValue(faq({ status: "published" }));
    renderTab([faq({ id: 20, status: "candidate", approval_stage_id: 3, allowed_actions: ["approve"] })]);
    fireEvent.click(await screen.findByRole("button", { name: "Duyệt FAQ #20" }));
    await waitFor(() => expect(kbFaqApi.approveFaq).toHaveBeenCalledWith(20));
  });
});

/**
 * R-32 (wave-4) — xoá mềm, CHỈ khi server đưa `delete` vào allowed_actions, và
 * phải xác nhận trước (phá huỷ + không hồi sinh).
 */
describe("R-32 — xoá mềm FAQ khi server cho phép", () => {
  it("không có `delete` trong allowed_actions ⇒ không có nút Xoá", async () => {
    renderTab([faq({ allowed_actions: ["edit", "retract"] })]);
    const table = await screen.findByRole("table", { name: /Danh sách FAQ/ });

    expect(within(table).queryByRole("button", { name: "Xoá FAQ #12" })).toBeNull();
  });

  it("có `delete` ⇒ hiện nút Xoá, xác nhận rồi mới gọi deleteFaq", async () => {
    vi.mocked(kbFaqApi.deleteFaq).mockResolvedValue(faq({ status: "deleted" }));
    renderTab([faq({ status: "published", allowed_actions: ["edit", "delete"] })]);

    fireEvent.click(await screen.findByRole("button", { name: "Xoá FAQ #12" }));
    // Chưa gọi gì cho tới khi xác nhận.
    expect(kbFaqApi.deleteFaq).not.toHaveBeenCalled();

    const dialog = await screen.findByRole("dialog", { name: "Xoá FAQ #12?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Xoá" }));

    await waitFor(() => expect(kbFaqApi.deleteFaq).toHaveBeenCalledWith(12));
  });

  it("Huỷ trong hộp xác nhận ⇒ không xoá", async () => {
    renderTab([faq({ status: "published", allowed_actions: ["delete"] })]);

    fireEvent.click(await screen.findByRole("button", { name: "Xoá FAQ #12" }));
    const dialog = await screen.findByRole("dialog", { name: "Xoá FAQ #12?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Huỷ" }));

    expect(kbFaqApi.deleteFaq).not.toHaveBeenCalled();
  });

  it("nhãn trạng thái `deleted` = “Đã xoá”", async () => {
    renderTab([faq({ status: "deleted", allowed_actions: [] })]);
    const table = await screen.findByRole("table", { name: /Danh sách FAQ/ });

    expect(within(table).getByText("Đã xoá")).toBeTruthy();
  });
});

describe("#10 — báo lỗi lưu FAQ theo đúng nguyên nhân", () => {
  it("thiếu quyền kb.faq.edit ⇒ nói “chưa có quyền”, không nói “dữ liệu lỗi”", async () => {
    const { ApiError } = await import("@/lib/http");
    // Shape thật của 403 FORBIDDEN_FAQ_EDIT (_kb_faq_http.require_faq_edit).
    vi.mocked(kbFaqApi.restoreFaq).mockRejectedValue(new ApiError(403, "Forbidden", JSON.stringify({
      detail: {
        error: "FORBIDDEN_FAQ_EDIT", required_permission: "kb.faq.edit",
        message_vi: "Anh chị chưa có quyền sửa FAQ (kb.faq.edit) — liên hệ quản trị nền tảng để được cấp quyền.",
      },
    })));
    renderTab([faq({ status: "candidate", approval_stage_id: null, allowed_actions: ["approve"] })]);

    fireEvent.click(await screen.findByRole("button", { name: "Duyệt FAQ #12" }));

    expect(await screen.findByText(/chưa có quyền sửa FAQ/)).toBeTruthy();
  });

  it("cổng từ chối khi duyệt (422) ⇒ hiện NGUYÊN VĂN lý do, không che", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbFaqApi.restoreFaq).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: {
        error: "VALIDATION_ERROR",
        message_vi: "Số “12 ngày” không còn trong mục văn bản nguồn.",
      },
    })));
    renderTab([faq({ status: "candidate", approval_stage_id: null, allowed_actions: ["approve"] })]);

    fireEvent.click(await screen.findByRole("button", { name: "Duyệt FAQ #12" }));

    expect(await screen.findByText("Số “12 ngày” không còn trong mục văn bản nguồn.")).toBeTruthy();
  });
});

describe("R-19 — hàng chờ phê duyệt nằm TRONG tab FAQ, dùng lại hộp thoại có sẵn", () => {
  /** Một bước duyệt + một câu đang chờ ở bước đó. */
  function withChain() {
    vi.mocked(kbFaqApi.approvalChain).mockResolvedValue({
      stages: [{
        id: 1, stage_key: "hr_staff", label: "HR soạn", role: "hr.operator",
        granularity: "per_question", ord: 1, can_edit: true, shared: true,
        pending_total: 1, can_act: true, can_edit_here: true, is_final: false,
      }],
      final_stage_key: "hr_staff", granularities: ["per_question", "per_document"],
    });
    vi.mocked(kbFaqApi.approvalQueue).mockResolvedValue({
      stage: {
        id: 1, stage_key: "hr_staff", label: "HR soạn", role: "hr.operator",
        granularity: "per_question", ord: 1, can_edit: true, shared: true,
        pending_total: 1, can_act: true, can_edit_here: true, is_final: false,
      },
      faq: [faq({ id: 99, status: "candidate" })], total: 1,
    });
  }

  it("chưa cấu hình chuỗi ⇒ tab FAQ không có hàng chờ (màn cũ không đổi)", async () => {
    renderTab([faq()]);

    await screen.findByRole("table", { name: /Danh sách FAQ/ });
    expect(screen.queryByText("Hàng chờ phê duyệt")).toBeNull();
    expect(screen.queryByRole("tab")).toBeNull();
  });

  it("có chuỗi ⇒ hiện hàng chờ theo bước, lấy nhãn bước từ API", async () => {
    withChain();
    renderTab([]);

    expect(await screen.findByText("Hàng chờ phê duyệt")).toBeTruthy();
    expect(screen.getByRole("tab", { name: /HR soạn/ })).toBeTruthy();
  });

  it("“Sửa” ở hàng chờ mở ĐÚNG form sửa FAQ của tab này (không bề mặt thứ hai)", async () => {
    withChain();
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue({
      ...faq({ id: 99 }), revisions: [], source_section_path: "Điều 5",
      source_section_text: "12 ngày mỗi năm.", unhelpful_in_window: 0,
      retract_threshold: 3, retract_window_days: 30,
    });
    renderTab([]);

    fireEvent.click(await screen.findByRole("button", { name: "Sửa" }));

    await waitFor(() => expect(kbFaqApi.getFaq).toHaveBeenCalledWith(99));
    // CI 19/10: form sửa là Card nằm dưới hàng chờ dài ⇒ bấm "Sửa" không thấy gì.
    // Phải là hộp thoại phủ (aria-modal), không phụ thuộc chỗ nó được gắn vào trang.
    const dialog = await screen.findByRole("dialog", { name: "Sửa FAQ #99" });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
  });

  it("“Yêu cầu chỉnh sửa” ở hàng chờ mở ĐÚNG hộp thoại ghi chú có sẵn", async () => {
    withChain();
    renderTab([]);

    fireEvent.click(await screen.findByRole("button", { name: "Yêu cầu chỉnh sửa FAQ #99" }));

    expect(await screen.findByText("Yêu cầu chỉnh sửa FAQ #99")).toBeTruthy();
    expect(screen.getByLabelText(/Cần sửa gì/)).toBeTruthy();
  });
});

/**
 * R-5 — cột "Nguồn" hiện NHÃN MỤC của backend, không phải thang mục thô.
 *
 * `section_label` do `kb_citation_compact.section_label` dựng (qua
 * `faq_store.with_section_label`), tức ĐÚNG luật mà chip trích dẫn trong chat
 * dùng. Gỡ `faqSectionLabel` khỏi cột này ⇒ "· dòng 154" hiện lại ở màn quản trị
 * và một mục bị gọi bằng hai tên ở hai màn. FE **không** tự cắt chuỗi (§13.1).
 */
describe("R-5 — cột Nguồn của tab FAQ đọc nhãn mục từ API", () => {
  const table = () => screen.findByRole("table", { name: /Danh sách FAQ/ });

  it("hiện `section_label`, KHÔNG hiện toạ độ ô của thang mục thô", async () => {
    renderTab([faq({
      section_path: "Bảng phụ cấp › Bảng phụ cấp · dòng 154",
      section_label: "Bảng phụ cấp",
    })]);

    expect(within(await table()).getByText("Bảng phụ cấp")).toBeTruthy();
    expect(within(await table()).queryByText(/dòng 154/)).toBeNull();
  });

  it("nhãn RỖNG (cả thang mục chỉ là địa chỉ ô) ⇒ “—”, KHÔNG rơi về thang mục thô", async () => {
    renderTab([faq({ section_path: "dòng 154", section_label: "" })]);

    expect(within(await table()).queryByText(/dòng 154/)).toBeNull();
    expect(within(await table()).getByText("—")).toBeTruthy();
  });

  it("THIẾU khoá (backend trước đợt này) ⇒ rơi về `section_path` nhưng vẫn sạch toạ độ", async () => {
    renderTab([faq({ section_path: "Bảng phụ cấp · dòng 154", section_label: undefined })]);

    expect(within(await table()).getByText("Bảng phụ cấp")).toBeTruthy();
    expect(within(await table()).queryByText(/dòng 154/)).toBeNull();
  });
});
