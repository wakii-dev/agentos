/**
 * Hàng chờ phê duyệt FAQ (R-19 · D-2) — test chốt điều quan trọng nhất của màn này:
 * **mọi bước đến từ dữ liệu**. Gỡ `GET /kb/approval/chain` ra khỏi luồng render,
 * hoặc hardcode 3 bước / nhãn / vai trong FE, là các test dưới đỏ ngay.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqApprovalBar } from "@/components/kb/FaqApprovalBar";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type {
  KbApprovalChain, KbApprovalStage, KbApprovalStageRow, KbApprovalWarning, KbFaq,
} from "@/lib/kbFaqTypes";

vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return { ...actual, kbLifecycleApi: { ...actual.kbLifecycleApi, listCancelReasons: vi.fn() } };
});

// Giữ nhãn + bộ bóc lỗi thật (chính là thứ test đo), chỉ chặn phần gọi mạng.
vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return {
    ...actual,
    kbFaqApi: {
      ...actual.kbFaqApi,
      approvalChain: vi.fn(), approvalQueue: vi.fn(), listApprovalStages: vi.fn(),
      approveFaq: vi.fn(), rejectFaq: vi.fn(), approveDocument: vi.fn(), cancelFaq: vi.fn(),
    },
  };
});

function stage(over: Partial<KbApprovalStage> = {}): KbApprovalStage {
  return {
    id: 1, stage_key: "hr_staff", label: "HR soạn", role: "hr.operator",
    granularity: "per_question", ord: 1, can_edit: true, shared: true,
    pending_total: 0, can_act: true, can_edit_here: true, is_final: false, ...over,
  };
}

function faq(over: Partial<KbFaq> = {}): KbFaq {
  return {
    id: 21, question: "Nghỉ phép năm được mấy ngày?", answer: "12 ngày mỗi năm.",
    answer_spans: [], paraphrases: [], section_path: "Điều 5", source_document_id: 7,
    section_id: 9, origin: "generated", status: "candidate", needs_review: false,
    needs_review_reason: null, effective_from: null, effective_to: null,
    published_by: null, published_at: null, reject_reason: null, retract_reason: null,
    revision: 1, edited_by: null, edited_at: null, created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-10T00:00:00Z", has_embedding: false, doc_code: "QĐ-2026-311",
    document_title: "Quy định nghỉ phép", document_status: "ready", scope_ids: [3],
    unhelpful_total: 0, approval_stage_id: 1, row_version: 3,
    // Hàng chờ mang `allowed_actions` của server (spec kb-doc-faq-lifecycle R-12).
    allowed_actions: ["edit", "approve", "cancel"], ...over,
  };
}

/** Một cảnh báo D-A2 (R-12/R-13): bước mà vai của nó đã mất `kb.faq.edit`. */
function warning(over: Partial<KbApprovalWarning> = {}): KbApprovalWarning {
  return {
    code: "APPROVAL_STAGE_UNACTIONABLE", shared: true, stage_key: "hr_staff",
    stage_id: 1, role: "hr.operator", pending: 7,
    message_vi: "Bước “HR soạn” (hr_staff) do vai hr.operator quyết định, nhưng vai "
      + "này không có quyền kb.faq.edit — hiện KHÔNG AI quyết được ở bước này.",
    ...over,
  };
}

/** Dựng màn với một chuỗi + hàng chờ của bước ĐANG hiện. */
function renderBar(
  stages: KbApprovalStage[], queueStage?: KbApprovalStage, rows: KbFaq[] = [],
  extra: Partial<KbApprovalChain> = {}, config: KbApprovalStageRow[] = [],
) {
  vi.mocked(kbFaqApi.approvalChain).mockResolvedValue({
    stages, final_stage_key: stages.at(-1)?.stage_key ?? "",
    granularities: ["per_question", "per_document"], ...extra,
  });
  vi.mocked(kbFaqApi.listApprovalStages).mockResolvedValue({
    stages: config, total: config.length, warnings: extra.warnings ?? [],
    granularities: ["per_question", "per_document"],
    statuses: ["active", "archived"], sod_modes: ["off", "no_prev_actor"],
  });
  vi.mocked(kbFaqApi.approvalQueue).mockImplementation(async ({ stage: key }) => {
    const target = stages.find((s) => s.stage_key === key) ?? queueStage ?? stages[0];
    return { stage: queueStage ?? target, faq: rows, total: rows.length };
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FaqApprovalBar onEdit={vi.fn()} onRequestChanges={vi.fn()} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("R-19 — các bước duyệt đến từ DỮ LIỆU, không hardcode", () => {
  it("chuỗi 2 cấp hiện ĐÚNG 2 tab với nhãn của backend (không phải 3 bước mặc định)", async () => {
    renderBar([
      stage({ id: 1, stage_key: "hr_staff", label: "HR soạn" }),
      stage({ id: 2, stage_key: "hr_boss", label: "Giám đốc nhân sự", role: "hr.approver", ord: 2, is_final: true }),
    ]);

    const tabs = await screen.findAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["HR soạn", "Giám đốc nhân sự"]);
  });

  it("chuỗi 3 cấp hiện 3 tab — cùng component, chỉ khác dữ liệu", async () => {
    renderBar([
      stage({ id: 1, stage_key: "hr_staff", label: "HR soạn" }),
      stage({ id: 2, stage_key: "hr_lead", label: "Trưởng phòng HR", ord: 2 }),
      stage({ id: 3, stage_key: "hr_director", label: "GĐ/PGĐ HR", ord: 3, is_final: true }),
    ]);

    expect(await screen.findAllByRole("tab")).toHaveLength(3);
  });

  it("badge số câu chờ lấy từ `pending_total` của từng bước", async () => {
    renderBar([
      stage({ stage_key: "hr_staff", label: "HR soạn", pending_total: 7 }),
      stage({ id: 2, stage_key: "hr_lead", label: "Trưởng phòng HR", ord: 2, pending_total: 0 }),
    ]);

    const tabs = await screen.findAllByRole("tab");
    expect(tabs[0].textContent).toContain("7");
    // 0 câu ⇒ KHÔNG hiện badge (một số 0 trên tab đọc như "có việc").
    expect(tabs[1].textContent).toBe("Trưởng phòng HR");
  });

  it("`stages: []` (chưa cấu hình chuỗi) ⇒ ẩn hẳn bề mặt duyệt", async () => {
    renderBar([]);

    await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
    expect(screen.queryByRole("tab")).toBeNull();
    expect(screen.queryByText("Hàng chờ phê duyệt")).toBeNull();
  });

  it("bấm sang tab khác thì xin hàng chờ theo ĐÚNG `stage_key` của bước đó", async () => {
    renderBar([
      stage({ stage_key: "hr_staff", label: "HR soạn" }),
      stage({ id: 2, stage_key: "hr_lead", label: "Trưởng phòng HR", ord: 2 }),
    ]);

    fireEvent.click(await screen.findByRole("tab", { name: /Trưởng phòng HR/ }));

    await waitFor(() =>
      expect(kbFaqApi.approvalQueue).toHaveBeenCalledWith({ category: "", stage: "hr_lead" }));
  });
});

describe("R-19 — nút nào tồn tại do dữ liệu của bước quyết định", () => {
  it("`can_act: false` + server không trao thao tác ⇒ không nút, và nói rõ bước thuộc vai nào", async () => {
    const reviewing = stage({ can_act: false, can_edit_here: false, role: "hr.lead" });
    renderBar([reviewing], reviewing, [faq({ allowed_actions: [] })]);

    expect(await screen.findByText(/do vai/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Duyệt FAQ/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Từ chối FAQ/ })).toBeNull();
  });

  it("server không trao `edit` (bước chỉ soát) ⇒ không có nút Sửa", async () => {
    const reviewOnly = stage({ can_act: true, can_edit: false, can_edit_here: false });
    renderBar([reviewOnly], reviewOnly, [faq({ allowed_actions: ["approve", "cancel"] })]);

    expect(await screen.findByRole("button", { name: "Duyệt FAQ #21" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Sửa/ })).toBeNull();
  });

  it("bước CUỐI nói rõ hệ quả: “Duyệt & phát hành”", async () => {
    const final = stage({ is_final: true });
    renderBar([final], final, [faq()]);

    expect(await screen.findByRole("button", { name: "Duyệt và phát hành FAQ #21" })).toBeTruthy();
  });

  it("bước `per_question` duyệt từng câu qua `approveFaq`", async () => {
    vi.mocked(kbFaqApi.approveFaq).mockResolvedValue(faq({ status: "published" }));
    renderBar([stage()], stage(), [faq()]);

    fireEvent.click(await screen.findByRole("button", { name: "Duyệt FAQ #21" }));

    await waitFor(() => expect(kbFaqApi.approveFaq).toHaveBeenCalledWith(21, "", 3, {}));
    expect(kbFaqApi.approveDocument).not.toHaveBeenCalled();
  });

  it("bước `per_document` KHÔNG có duyệt từng câu, chỉ phát hành cả văn bản", async () => {
    vi.mocked(kbFaqApi.approveDocument).mockResolvedValue({
      document_id: 7, stage: stage({ granularity: "per_document" }),
      published_faq_ids: [21, 22], advanced_faq_ids: [], next_stage: null,
    });
    const release = stage({
      id: 3, stage_key: "hr_director", label: "GĐ/PGĐ HR", role: "hr.approver",
      granularity: "per_document", ord: 3, is_final: true,
    });
    renderBar([release], release, [faq({ id: 21 }), faq({ id: 22 })]);

    const btn = await screen.findByRole("button", { name: /Phát hành văn bản QĐ-2026-311/ });
    expect(screen.queryByRole("button", { name: /Duyệt FAQ/ })).toBeNull();
    fireEvent.click(btn);

    // `stage` được gửi kèm: quyết định phải thuộc ĐÚNG bước màn đang hiện.
    await waitFor(() =>
      expect(kbFaqApi.approveDocument).toHaveBeenCalledWith(7, {
        stage: "hr_director", row_versions: { 21: 3, 22: 3 },
      }));
  });

  it("một văn bản = MỘT nút phát hành, dù có nhiều câu chờ", async () => {
    const release = stage({ granularity: "per_document", is_final: true });
    renderBar([release], release, [
      faq({ id: 21, source_document_id: 7 }),
      faq({ id: 22, source_document_id: 7 }),
      faq({ id: 23, source_document_id: 8, doc_code: "QĐ-2026-312" }),
    ]);

    const buttons = await screen.findAllByRole("button", { name: /Phát hành văn bản/ });
    expect(buttons).toHaveLength(2);
    expect(await screen.findByText("2 câu đang chờ")).toBeTruthy();
  });
});

describe("R-7 — huỷ có mã lý do, lỗi hiện nguyên văn message_vi", () => {
  it("“Huỷ” mở hộp thoại mã lý do; gửi `cancelFaq` kèm mã + row_version", async () => {
    vi.mocked(kbLifecycleApi.listCancelReasons).mockResolvedValue({
      reasons: [{ id: 1, shared: true, code: "SAI_SO_LIEU", label: "Sai số liệu", counts_for_ai: true,
        ocr_only: false, requires_note: false, ord: 1, status: "active" }],
      total: 1, statuses: ["active", "archived"], seeded_codes: [], always_active: "KHAC",
    });
    vi.mocked(kbFaqApi.cancelFaq).mockResolvedValue(faq({ status: "rejected" }));
    renderBar([stage()], stage(), [faq()]);

    fireEvent.click(await screen.findByRole("button", { name: "Huỷ FAQ #21" }));
    const select = await screen.findByLabelText(/Mã lý do huỷ/);
    await screen.findByRole("option", { name: /SAI_SO_LIEU/ });
    fireEvent.change(select, { target: { value: "SAI_SO_LIEU" } });
    fireEvent.click(screen.getByRole("button", { name: "Huỷ FAQ" }));

    await waitFor(() => expect(kbFaqApi.cancelFaq).toHaveBeenCalledWith(21, {
      reason_code: "SAI_SO_LIEU", note: "", row_version: 3,
    }));
  });

  it("403 FORBIDDEN_APPROVAL_STAGE ⇒ hiện câu tiếng Việt của backend, không câu chung", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbFaqApi.approveFaq).mockRejectedValue(new ApiError(403, "Forbidden", JSON.stringify({
      detail: {
        error: "FORBIDDEN_APPROVAL_STAGE", stage_key: "hr_lead", required_role: "hr.lead",
        message_vi: "Bước “Trưởng phòng HR” chỉ vai hr.lead được duyệt.",
      },
    })));
    renderBar([stage()], stage(), [faq()]);

    fireEvent.click(await screen.findByRole("button", { name: "Duyệt FAQ #21" }));

    expect(await screen.findByText("Bước “Trưởng phòng HR” chỉ vai hr.lead được duyệt.")).toBeTruthy();
  });

  it("409 WRONG_GRANULARITY khi phát hành ⇒ hiện nguyên văn lý do", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbFaqApi.approveDocument).mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({
        detail: {
          error: "WRONG_GRANULARITY",
          message_vi: "Bước này duyệt từng câu, không duyệt theo văn bản.",
        },
      })),
    );
    const release = stage({ granularity: "per_document", is_final: true });
    renderBar([release], release, [faq()]);

    fireEvent.click(await screen.findByRole("button", { name: /Phát hành văn bản/ }));

    expect(await screen.findByText("Bước này duyệt từng câu, không duyệt theo văn bản.")).toBeTruthy();
  });

  it("hàng bị gửi lại vẫn nằm trong hàng chờ, kèm ghi chú của người duyệt", async () => {
    renderBar([stage()], stage(), [
      faq({ status: "changes_requested", review_note: "Thiếu mốc 3 ngày làm việc" }),
    ]);

    const table = await screen.findByRole("table", { name: /Hàng chờ duyệt/ });
    expect(within(table).getByText(/Thiếu mốc 3 ngày làm việc/)).toBeTruthy();
    // "Yêu cầu chỉnh sửa" là CẢ nhãn trạng thái (Badge = <span>) và chữ trên nút,
    // nên khẳng định đúng cái nhãn (như test của FaqTab).
    expect(
      within(table).getAllByText("Yêu cầu chỉnh sửa").some((el) => el.tagName === "SPAN"),
    ).toBe(true);
  });

  it("hàng chờ lỗi (409 STAGE_NOT_FOUND) ⇒ báo lỗi, không hiện danh sách rỗng", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbFaqApi.approvalChain).mockResolvedValue({
      stages: [stage()], final_stage_key: "hr_staff",
      granularities: ["per_question", "per_document"],
    });
    vi.mocked(kbFaqApi.approvalQueue).mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({
        detail: { error: "STAGE_NOT_FOUND", message_vi: "Không có bước duyệt 'hr_staff' đang hoạt động." },
      })),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <FaqApprovalBar />
      </QueryClientProvider>,
    );

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByText(/Không có câu nào chờ/)).toBeNull();
  });
});

/**
 * R-5 — hàng chờ duyệt cũng đọc `section_label` của API.
 *
 * Hàng chờ đọc XUYÊN QUA `faq_store.list_faq` (`faq_approval.pending_for_stage`),
 * nên nhãn về đây miễn phí cùng một luật với tab FAQ và chip trích dẫn. Gỡ
 * `faqSectionLabel` khỏi cột Nguồn ⇒ test này đỏ vì "dòng 154" hiện ra.
 */
describe("R-5 — cột Nguồn của hàng chờ duyệt đọc nhãn mục từ API", () => {
  it("hiện `section_label`, KHÔNG hiện toạ độ ô", async () => {
    renderBar(
      [stage({ stage_key: "hr_staff", label: "HR soạn", pending_total: 1 })],
      undefined,
      [faq({
        section_path: "Bảng phụ cấp › Bảng phụ cấp · dòng 154",
        section_label: "Bảng phụ cấp",
      })],
    );

    expect(await screen.findByText("Bảng phụ cấp")).toBeTruthy();
    expect(screen.queryByText(/dòng 154/)).toBeNull();
  });
});

describe("R-13 — chuỗi theo danh mục · biểu ngữ D-A2 · trạng thái “không ai quyết được”", () => {
  it("biểu ngữ D-A2 nói rõ mấy bước hỏng + bao nhiêu FAQ đang đóng băng", async () => {
    renderBar([stage()], undefined, [faq()], { warnings: [warning({ pending: 7 })] });

    const banner = await screen.findByRole("alert");
    expect(banner.textContent).toContain("1 bước không ai quyết được");
    expect(banner.textContent).toContain("7 FAQ đang bị đóng băng");
    // Câu tiếng Việt hiện NGUYÊN VĂN của backend (một nguồn chữ, R-10).
    expect(banner.textContent).toContain("không có quyền kb.faq.edit");
  });

  it("hàng chờ RỖNG ở bước hỏng nói “không ai quyết được”, KHÔNG phải “hết việc”", async () => {
    renderBar([stage()], undefined, [], { warnings: [warning()] });

    expect(await screen.findByText(/Bước “HR soạn” hiện không ai quyết được/)).toBeTruthy();
    expect(screen.queryByText(/Không có câu nào chờ ở bước/)).toBeNull();
  });

  it("hàng chờ rỗng ở bước BÌNH THƯỜNG vẫn là “hết việc” (không báo động sai)", async () => {
    renderBar([stage()], undefined, []);

    expect(await screen.findByText(/Không có câu nào chờ ở bước “HR soạn”/)).toBeTruthy();
    expect(screen.queryByText(/không ai quyết được/)).toBeNull();
  });

  it("tab của bước hỏng có badge “không ai quyết” để thấy ngay trên thanh bước", async () => {
    renderBar([
      stage({ id: 1, stage_key: "hr_staff", label: "HR soạn" }),
      stage({ id: 2, stage_key: "hr_boss", label: "GĐ nhân sự", ord: 2, is_final: true }),
    ], undefined, [], { warnings: [warning({ stage_key: "hr_boss", stage_id: 2 })] });

    const tabs = await screen.findAllByRole("tab");
    expect(tabs[0].textContent).not.toContain("không ai quyết");
    expect(tabs[1].textContent).toContain("không ai quyết");
  });

  it("chọn danh mục ⇒ hỏi ĐÚNG chuỗi + hàng chờ của danh mục đó (`?category=`)", async () => {
    const shared: KbApprovalStageRow = {
      id: 1, shared: true, category_id: null, category_slug: null,
      category_label: null, stage_key: "hr_staff", label: "HR soạn",
      role: "hr.operator", granularity: "per_question", can_edit: true, ord: 10,
      status: "active", sod_mode: "off",
    };
    const finance: KbApprovalStageRow = {
      ...shared, id: 2, shared: false, category_id: 4,
      category_slug: "finance-accounting", category_label: "Tài chính – Kế toán",
      stage_key: "af-review", label: "AF soát", role: "finance.operator",
    };
    renderBar([stage()], undefined, [faq()], {}, [shared, finance]);

    const picker = await screen.findByLabelText("Chuỗi của danh mục");
    fireEvent.change(picker, { target: { value: "finance-accounting" } });

    await waitFor(() =>
      expect(kbFaqApi.approvalChain).toHaveBeenCalledWith("finance-accounting"));
    await waitFor(() => expect(kbFaqApi.approvalQueue).toHaveBeenCalledWith(
      expect.objectContaining({ category: "finance-accounting" })));
  });

  it("khoá tab là cặp (stage_key, category_slug) — cùng mã bước ở hai chuỗi KHÔNG trộn", async () => {
    // Nếu FE dùng mỗi `stage_key` làm key, React gộp/nhầm hai bước này làm một.
    renderBar([
      stage({ id: 1, stage_key: "draft-review", label: "HR soạn", category_slug: "" }),
      stage({ id: 2, stage_key: "draft-review", label: "AF soạn", ord: 2,
              category_id: 4, category_slug: "finance-accounting",
              category_label: "Tài chính – Kế toán" }),
    ], undefined, []);

    const tabs = await screen.findAllByRole("tab");
    expect(tabs).toHaveLength(2);
    expect(tabs.map((t) => t.textContent)).toEqual(["HR soạn", "AF soạn"]);
  });

  it("bước chỉ có theo danh mục mà không có danh mục ⇒ hiện câu “không chọn hộ”", async () => {
    renderBar([], undefined, [], {
      ambiguous: [{
        stage_key: "af-review", category_ids: [4, 5],
        category_labels: ["Tài chính – Kế toán", "Nhân sự"],
        code: "STAGE_AMBIGUOUS",
        message_vi: "Bước “af-review” chỉ được cấu hình theo DANH MỤC (Tài chính – "
          + "Kế toán · Nhân sự) và FAQ/yêu cầu này không có danh mục — hệ thống "
          + "không tự chọn hộ.",
      }],
    });

    // `stages: []` nhưng KHÔNG được ẩn im lặng: đó là lúc nội dung sẽ tự phát hành.
    expect(await screen.findByText(/không tự chọn hộ/)).toBeTruthy();
  });

  it("câu trong hàng chờ hiện DANH MỤC — người duyệt biết mình đang ở chuỗi nào", async () => {
    renderBar([stage()], undefined, [faq({ category_label: "Tài chính – Kế toán" })]);

    const table = await screen.findByRole("table", { name: /Hàng chờ duyệt/ });
    expect(within(table).getByText("Tài chính – Kế toán")).toBeTruthy();
  });
});
