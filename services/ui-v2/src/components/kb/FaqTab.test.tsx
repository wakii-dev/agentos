import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqTab } from "@/components/kb/FaqTab";
import { kbApi } from "@/lib/kbApi";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import type { KbMyPermissions } from "@/lib/kbLifecycleTypes";

// Giữ nhãn + parse lỗi thật (đó chính là thứ test này đo), chỉ chặn phần gọi mạng.
vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return {
    ...actual,
    kbFaqApi: {
      ...actual.kbFaqApi,
      listFaq: vi.fn(), restoreFaq: vi.fn(), retractFaq: vi.fn(), acknowledgeFaq: vi.fn(),
      approveFaq: vi.fn(), getFaq: vi.fn(), approvalChain: vi.fn(),
    },
  };
});
vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, listCategories: vi.fn(), listDocuments: vi.fn() } };
});
vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return {
    ...actual,
    kbLifecycleApi: {
      ...actual.kbLifecycleApi,
      myPermissions: vi.fn(), listLifecycleSettings: vi.fn(), listCancelReasons: vi.fn(),
      listWarnings: vi.fn(),
    },
  };
});

// Mặc định Chờ duyệt: lọt bộ lọc mặc định "Còn hoạt động" (= Mở + Chờ duyệt, R-50).
function faq(over: Partial<KbFaq> = {}): KbFaq {
  return {
    id: 12, question: "Nghỉ phép năm được mấy ngày?", answer: "12 ngày mỗi năm.",
    answer_spans: [], paraphrases: [], section_path: "Điều 5", source_document_id: 7,
    section_id: 9, origin: "generated", status: "candidate", needs_review: false,
    needs_review_reason: null, effective_from: null, effective_to: null,
    published_by: "gate:v3", published_at: null, reject_reason: null, retract_reason: null,
    revision: 1, edited_by: null, edited_at: null, created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-10T00:00:00Z", has_embedding: true, doc_code: "QĐ-2026-311",
    document_title: "Quy định nghỉ phép", document_status: "ready", scope_ids: [3],
    unhelpful_total: 0, allowed_actions: ["edit"], review_state: "pending",
    document_display_code: "VB-2026-00012", department_slug: "hr", row_version: 1, ...over,
  };
}

function perms(over: Partial<KbMyPermissions> = {}): KbMyPermissions {
  return { source: "groups", departments: [], admin_read_only: false, notice: "", ...over };
}

function renderTab(rows: KbFaq[], truncated?: boolean) {
  vi.mocked(kbFaqApi.listFaq).mockResolvedValue({
    faq: rows, truncated, retract_threshold: 3, retract_window_days: 30,
    statuses: ["candidate", "published", "rejected", "retracted", "archived", "changes_requested"],
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><FaqTab /></QueryClientProvider>);
}

const table = () => screen.findByRole("table", { name: /Danh sách FAQ/ });

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbFaqApi.approvalChain).mockResolvedValue({
    stages: [], final_stage_key: "", granularities: ["per_question", "per_document"],
  });
  vi.mocked(kbApi.listCategories).mockResolvedValue({
    categories: [{ id: 1, shared: true, slug: "human-resources", label: "Nhân sự", ord: 10, status: "active" }],
    count: 1, statuses: ["active", "archived"],
  });
  vi.mocked(kbApi.listDocuments).mockResolvedValue({ documents: [] } as never);
  vi.mocked(kbLifecycleApi.myPermissions).mockResolvedValue(perms());
  vi.mocked(kbLifecycleApi.listLifecycleSettings).mockResolvedValue({
    settings: [
      { id: 1, shared: true, department_slug: null, key: "role_label_author", value: "Nhân viên soạn" },
      { id: 2, shared: true, department_slug: null, key: "role_label_lead", value: "Trưởng bộ phận" },
      { id: 3, shared: false, department_slug: "hr", key: "role_label_author", value: "NV" },
      { id: 4, shared: false, department_slug: "hr", key: "role_label_lead", value: "HR Lead" },
    ],
    total: 4, keys: ["role_label_author", "role_label_lead"], tenant_wide_keys: [],
  });
  vi.mocked(kbLifecycleApi.listCancelReasons).mockResolvedValue({
    reasons: [{ id: 1, shared: true, code: "SAI_SO_LIEU", label: "Sai số liệu", counts_for_ai: true,
      ocr_only: false, requires_note: false, ord: 1, status: "active" }],
  } as never);
});

describe("R-50 — tab con Cấp 1 / Cấp 2 / Tất cả", () => {
  const rows = [
    // Cấp 1: AI sinh, Mở, văn bản chưa tra cứu.
    faq({ id: 1, review_state: "open", status: "candidate", origin_kind: "AI", document_serving: false }),
    // Cấp 2: Chờ duyệt.
    faq({ id: 2, review_state: "pending", status: "candidate", origin_kind: "MANUAL_AUTHOR" }),
    // Cấp 2: Mở nhưng văn bản đang tra cứu (owner-lock D-4).
    faq({ id: 3, review_state: "open", status: "candidate", origin_kind: "AI", document_serving: true }),
    // Cấp 2: Mở, nguồn LEAD.
    faq({ id: 4, review_state: "open", status: "candidate", origin_kind: "LEAD" }),
    // Không hàng chờ nào: Đã duyệt; Mở nhưng văn bản đã gỡ.
    faq({ id: 5, review_state: "approved" }),
    faq({ id: 6, review_state: "open", status: "candidate", origin_kind: "AI", document_lifecycle: "removed" }),
  ];

  it("số đếm mỗi tab con khớp luật hàng chờ trên cùng dữ liệu", async () => {
    renderTab(rows);
    await table();
    expect(screen.getByTestId("faq-sub-count-c1").textContent).toBe("1");
    expect(screen.getByTestId("faq-sub-count-c2").textContent).toBe("3");
    // Mặc định "Còn hoạt động" (Mở + Chờ duyệt) ⇒ Tất cả không gồm hàng Đã duyệt (#5).
    expect(screen.getByTestId("faq-sub-count-all").textContent).toBe("5");
    // "Mọi trạng thái" ⇒ Tất cả = 6; số Cấp 1 / Cấp 2 không đổi (chỉ chứa Mở / Chờ duyệt).
    fireEvent.change(screen.getByLabelText("Trạng thái"), { target: { value: "" } });
    expect(screen.getByTestId("faq-sub-count-all").textContent).toBe("6");
    expect(screen.getByTestId("faq-sub-count-c1").textContent).toBe("1");
    expect(screen.getByTestId("faq-sub-count-c2").textContent).toBe("3");
  });

  it("chọn tab con ⇒ chỉ hiện hàng của nó; Tất cả là mặc định khi người xem không có cấp", async () => {
    renderTab(rows);
    await table();
    expect(screen.getByTestId("faq-sub-all").getAttribute("aria-selected")).toBe("true");

    fireEvent.click(screen.getByTestId("faq-sub-c1"));
    expect(screen.getByTestId("faq-row-1")).toBeTruthy();
    expect(screen.queryByTestId("faq-row-2")).toBeNull();

    fireEvent.click(screen.getByTestId("faq-sub-c2"));
    for (const id of [2, 3, 4]) expect(screen.getByTestId(`faq-row-${id}`)).toBeTruthy();
    expect(screen.queryByTestId("faq-row-1")).toBeNull();
    expect(screen.queryByTestId("faq-row-5")).toBeNull();
  });

  it("nhãn vai theo phòng ban của người xem (role_label_*) và tab con mặc định theo cấp", async () => {
    vi.mocked(kbLifecycleApi.myPermissions).mockResolvedValue(
      perms({ departments: [{ department: "hr", level: "lead" }] }));
    renderTab(rows);
    await table();
    await waitFor(() => expect(screen.getByTestId("faq-sub-c1").textContent).toContain("Cấp 1 · NV duyệt từng câu"));
    expect(screen.getByTestId("faq-sub-c2").textContent).toContain("Cấp 2 · HR Lead duyệt từng câu");
    expect(screen.getByTestId("faq-sub-c2").getAttribute("aria-selected")).toBe("true");
  });
});

describe("R-50 — nhóm theo văn bản gốc", () => {
  const rows = [
    faq({ id: 1, source_document_id: 7, document_serving: true }),
    faq({ id: 2, source_document_id: 7 , document_serving: true }),
    faq({ id: 3, source_document_id: 8, document_display_code: "VB-2026-00020",
      document_title: "Quy chế lương", document_serving: false }),
  ];

  it("dòng nhóm có mã, tên, badge tra cứu, số FAQ; thu gọn / mở", async () => {
    renderTab(rows);
    await table();
    const g7 = screen.getByTestId("faq-group-doc-7");
    expect(within(g7).getByText("VB-2026-00012")).toBeTruthy();
    expect(within(g7).getByText("Quy định nghỉ phép")).toBeTruthy();
    expect(within(g7).getByText("● Đang tra cứu")).toBeTruthy();
    expect(within(g7).getByText("2 FAQ")).toBeTruthy();
    expect(within(screen.getByTestId("faq-group-doc-8")).getByText("Chưa tra cứu")).toBeTruthy();

    const toggle = within(g7).getByRole("button", { name: "Thu gọn VB-2026-00012" });
    fireEvent.click(toggle);
    expect(screen.queryByTestId("faq-row-1")).toBeNull();
    expect(screen.getByTestId("faq-row-3")).toBeTruthy();
    fireEvent.click(within(g7).getByRole("button", { name: "Mở VB-2026-00012" }));
    expect(screen.getByTestId("faq-row-1")).toBeTruthy();
  });

  it("“+ Thêm FAQ vào văn bản này” mở form thêm với đúng văn bản", async () => {
    renderTab(rows);
    await table();
    fireEvent.click(within(screen.getByTestId("faq-group-doc-8"))
      .getByRole("button", { name: /Thêm FAQ vào văn bản VB-2026-00020/ }));
    const dialog = await screen.findByRole("dialog", { name: "Thêm FAQ" });
    expect((within(dialog).getByLabelText("Văn bản gốc") as HTMLSelectElement).value).toBe("8");
  });

  it("Quản trị chỉ xem ⇒ không có nút thêm, có nhãn “Chỉ xem”", async () => {
    vi.mocked(kbLifecycleApi.myPermissions).mockResolvedValue(perms({ admin_read_only: true }));
    renderTab(rows);
    await table();
    expect(await screen.findByText("Chỉ xem")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Thêm FAQ/ })).toBeNull();
  });
});

describe("R-50 — “Cách hỏi cùng ý” 3 câu + “+n câu nữa”", () => {
  it("hiện 3 câu, mở thêm, thu gọn", async () => {
    renderTab([faq({ paraphrases: ["c1", "c2", "c3", "c4", "c5"] })]);
    const box = await screen.findByTestId("faq-paraphrases-12");
    expect(within(box).getByText("Cách hỏi cùng ý (5)")).toBeTruthy();
    expect(within(box).getAllByRole("listitem")).toHaveLength(3);
    fireEvent.click(within(box).getByRole("button", { name: "+ 2 câu nữa" }));
    expect(within(box).getAllByRole("listitem")).toHaveLength(5);
    fireEvent.click(within(box).getByRole("button", { name: "Thu gọn" }));
    expect(within(box).getAllByRole("listitem")).toHaveLength(3);
  });

  it("không có câu nào ⇒ nói rõ", async () => {
    renderTab([faq()]);
    expect(within(await table()).getByText("Chưa khai báo cách hỏi cùng ý.")).toBeTruthy();
  });
});

describe("R-2 / R-36 — trạng thái, huỷ (người huỷ + cấp), gỡ GO_LE", () => {
  it("nhãn 5 trạng thái; huỷ hiện nhãn vai của phòng ban + cấp + mã; gỡ GO_LE", async () => {
    renderTab([
      faq({ id: 1, status: "candidate", review_state: "open", display_code: "VB-2026-00012-F001" }),
      faq({ id: 3, status: "rejected", review_state: "cancelled", cancel_reason_code: "SAI_SO_LIEU",
        cancel_by: "LEAD", cancel_level: "CAP_2", cancel_note: "lệch bảng" }),
      faq({ id: 5, status: "retracted", review_state: "removed", removal_code: "GO_LE" }),
    ]);
    fireEvent.change(await screen.findByLabelText("Trạng thái"), { target: { value: "" } });
    const t = await table();
    expect(within(t).getByText("VB-2026-00012-F001")).toBeTruthy();
    expect(within(screen.getByTestId("faq-status-1")).getByText("Mở")).toBeTruthy();
    expect(within(screen.getByTestId("faq-status-3")).getByText("Huỷ")).toBeTruthy();
    expect(within(screen.getByTestId("faq-status-5")).getByText("Đã gỡ")).toBeTruthy();
    const cancel = screen.getByTestId("faq-cancel-3");
    await waitFor(() => expect(cancel.textContent).toContain("Huỷ bởi HR Lead (Cấp 2)"));
    expect(cancel.textContent).toContain("SAI_SO_LIEU");
    expect(within(t).getByText("GO_LE")).toBeTruthy();
    expect(within(t).getByText(/Trưởng bộ phận gỡ/)).toBeTruthy();
  });

  it("ô trạng thái: Còn hoạt động (mặc định) · 6 trạng thái (+ Cổng chặn, #2769) — không còn trạng thái cũ", async () => {
    renderTab([faq()]);
    const select = await screen.findByLabelText("Trạng thái") as HTMLSelectElement;
    expect(select.value).toBe("active");
    const options = Array.from(select.querySelectorAll("option")).map((o) => o.textContent);
    expect(options).toEqual([
      "Còn hoạt động", "Mọi trạng thái", "Mở", "Chờ duyệt", "Đã duyệt", "Huỷ", "Đã gỡ", "Cổng chặn",
    ]);
  });

  it("R-50: “Còn hoạt động” = Mở + Chờ duyệt — ẩn Đã duyệt / Huỷ / Đã gỡ; “Mọi trạng thái” hiện lại", async () => {
    renderTab([
      faq({ id: 1, review_state: "open", status: "candidate" }),
      faq({ id: 2, review_state: "approved" }),
      faq({ id: 3, review_state: "cancelled", status: "rejected" }),
      faq({ id: 4, review_state: "pending" }),
      faq({ id: 5, review_state: "removed", status: "retracted" }),
    ]);
    await table();
    const shown = () => screen.queryAllByTestId(/^faq-row-/).map((r) => r.getAttribute("data-testid")).sort();
    expect(shown()).toEqual(["faq-row-1", "faq-row-4"]);
    fireEvent.change(screen.getByLabelText("Trạng thái"), { target: { value: "" } });
    expect(shown()).toEqual(["faq-row-1", "faq-row-2", "faq-row-3", "faq-row-4", "faq-row-5"]);
  });
});

describe("R-50 — bộ lọc mới", () => {
  const rows = [
    faq({ id: 1, origin_kind: "AI", gate_override: { reason: "OCR đọc sai số" } }),
    faq({ id: 2, origin_kind: "MANUAL_LEAD", display_code: "VB-2026-00012-F002" }),
    faq({ id: 3, review_state: "cancelled", status: "rejected", cancel_by: "AUTHOR",
      cancel_reason_code: "SAI_SO_LIEU" }),
    faq({ id: 4, review_state: "cancelled", status: "rejected", cancel_by: "LEAD", cancel_reason_code: "KHAC" }),
  ];
  const visible = () => screen.queryAllByTestId(/^faq-row-/).map((r) => r.getAttribute("data-testid"));

  it("đã vượt cổng · nguồn sinh · người huỷ · mã lý do huỷ", async () => {
    renderTab(rows);
    await table();
    fireEvent.click(screen.getByLabelText("Đã vượt cổng"));
    expect(visible()).toEqual(["faq-row-1"]);
    expect(screen.getByText("Đã vượt cổng bám văn bản — OCR đọc sai số")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Đã vượt cổng"));

    fireEvent.change(screen.getByLabelText("Nguồn sinh"), { target: { value: "MANUAL_LEAD" } });
    expect(visible()).toEqual(["faq-row-2"]);
    fireEvent.change(screen.getByLabelText("Nguồn sinh"), { target: { value: "" } });

    fireEvent.change(screen.getByLabelText("Trạng thái"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Người huỷ"), { target: { value: "AUTHOR" } });
    expect(visible()).toEqual(["faq-row-3"]);
    fireEvent.change(screen.getByLabelText("Người huỷ"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Mã lý do huỷ"), { target: { value: "SAI_SO_LIEU" } });
    expect(visible()).toEqual(["faq-row-3"]);
  });

  it("quá hạn duyệt ⇒ đọc cảnh báo faq_over_sla, chỉ giữ FAQ trong đó", async () => {
    vi.mocked(kbLifecycleApi.listWarnings).mockResolvedValue({
      day: "2026-10-28", counts: { faq_over_sla: 1 },
      items: [{ kind: "faq_over_sla", document_id: 7, display_code: "VB-2026-00012", title: "x",
        uploader_username: null, category_id: 1, department_slug: "hr", since: null, sla: 2, count: 1,
        faq: [{ faq_id: 2, display_seq: 2, question: "q" }] }],
    });
    renderTab(rows);
    await table();
    fireEvent.click(screen.getByLabelText("Quá hạn duyệt (SLA)"));
    await waitFor(() => expect(visible()).toEqual(["faq-row-2"]));
    expect(kbLifecycleApi.listWarnings).toHaveBeenCalledWith({ kind: ["faq_over_sla"] });
  });

  it("mã VB-… lọc trên mã hiển thị (không gửi q); từ khoá gửi q cho server", async () => {
    renderTab(rows);
    await table();
    fireEvent.change(screen.getByTestId("faq-search"), { target: { value: "VB-2026-00012-F002" } });
    await waitFor(() => expect(visible()).toEqual(["faq-row-2"]));
    expect(vi.mocked(kbFaqApi.listFaq).mock.calls.every(([f]) => f?.q === undefined)).toBe(true);

    fireEvent.change(screen.getByTestId("faq-search"), { target: { value: "nghỉ phép" } });
    await waitFor(() => expect(kbFaqApi.listFaq).toHaveBeenCalledWith(
      expect.objectContaining({ q: "nghỉ phép", limit: 500 })));
  });

  it("trạng thái gửi lên server (#3102): mặc định Mở + Chờ duyệt; đổi ô lọc ⇒ tải lại theo trạng thái mới", async () => {
    renderTab(rows);
    await table();
    expect(kbFaqApi.listFaq).toHaveBeenCalledWith(
      expect.objectContaining({ review_state: ["open", "pending"] }));
    fireEvent.change(screen.getByLabelText("Trạng thái"), { target: { value: "blocked" } });
    await waitFor(() => expect(kbFaqApi.listFaq).toHaveBeenCalledWith(
      expect.objectContaining({ review_state: ["blocked"] })));
    fireEvent.change(screen.getByLabelText("Trạng thái"), { target: { value: "" } });
    await waitFor(() => expect(vi.mocked(kbFaqApi.listFaq).mock.calls.at(-1)?.[0]?.review_state)
      .toBeUndefined());
  });
});

describe("R-34 / R-50 — duyệt nhanh trên danh sách, không còn nút cũ", () => {
  it("không có Khôi phục / Thu hồi kiểu cũ / Xác nhận vẫn đúng / Xoá, kể cả khi server cũ gửi", async () => {
    renderTab([faq({ allowed_actions: ["edit", "retract", "restore", "acknowledge", "delete", "request_changes"] })]);
    const t = await table();
    expect(within(t).getAllByTestId(/^faq-action-/).map((b) => b.getAttribute("data-testid")))
      .toEqual(["faq-action-edit-12"]);
    expect(screen.queryByText(/Khôi phục|Xác nhận vẫn đúng|Yêu cầu chỉnh sửa/)).toBeNull();
  });

  it("Cấp 2 ở Mở ⇒ “Duyệt thẳng”, gửi row_version của hàng", async () => {
    vi.mocked(kbFaqApi.approveFaq).mockResolvedValue(faq({ status: "published" }));
    renderTab([faq({ id: 20, status: "candidate", review_state: "open", approval_stage_id: 3,
      row_version: 7, allowed_actions: ["approve", "override_gate", "cancel"] })]);
    fireEvent.click(await screen.findByRole("button", { name: "Duyệt thẳng FAQ #20" }));
    await waitFor(() => expect(kbFaqApi.approveFaq).toHaveBeenCalledWith(20, "", 7, {}));
    expect(screen.getByRole("button", { name: "Huỷ FAQ #20" })).toBeTruthy();
  });

  it("BR-19 — 409 STALE_VERSION ⇒ “Đã được X xử lý lúc …” và tải lại danh sách", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbFaqApi.approveFaq).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      detail: { error: "STALE_VERSION", edited_by: "hr.lead", updated_at: "2026-10-28T03:00:00Z" },
    })));
    renderTab([faq({ id: 21, status: "candidate", review_state: "pending", approval_stage_id: 4,
      allowed_actions: ["approve"] })]);
    fireEvent.click(await screen.findByRole("button", { name: "Duyệt FAQ #21" }));
    expect(await screen.findByText(/Đã được hr\.lead xử lý/)).toBeTruthy();
    await waitFor(() => expect(vi.mocked(kbFaqApi.listFaq).mock.calls.length).toBeGreaterThan(1));
  });

  it("cổng từ chối ⇒ hiện NGUYÊN VĂN lý do", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbFaqApi.restoreFaq).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: { error: "VALIDATION_ERROR", message_vi: "Số “12 ngày” không còn trong mục văn bản nguồn." },
    })));
    renderTab([faq({ status: "candidate", review_state: "open", approval_stage_id: null,
      allowed_actions: ["approve"] })]);
    fireEvent.click(await screen.findByRole("button", { name: "Duyệt FAQ #12" }));
    expect(await screen.findByText("Số “12 ngày” không còn trong mục văn bản nguồn.")).toBeTruthy();
  });

  it("không còn dải “FAQ sửa tay chờ xem lại” (R-34)", async () => {
    renderTab([faq({ needs_review: true })]);
    await table();
    expect(screen.queryByText(/chờ xem lại/)).toBeNull();
  });
});

describe("R-5 — nhãn mục nguồn đọc từ API", () => {
  it("hiện `section_label`, không hiện toạ độ ô", async () => {
    renderTab([faq({ section_path: "Bảng phụ cấp › Bảng phụ cấp · dòng 154", section_label: "Bảng phụ cấp" })]);
    expect(within(await table()).getByText("Bảng phụ cấp")).toBeTruthy();
    expect(within(await table()).queryByText(/dòng 154/)).toBeNull();
  });
});

describe("Trần 500 dòng của danh sách FAQ (review S12)", () => {
  it("đủ trần ⇒ nói rõ số đếm chỉ tính trên trang đã tải; dưới trần ⇒ không", async () => {
    renderTab(Array.from({ length: 500 }, (_, i) => faq({ id: i + 1 })));
    expect(await screen.findByTestId("faq-list-capped")).toBeTruthy();
  });

  it("dưới trần ⇒ không có ghi chú", async () => {
    renderTab([faq({ id: 1 })]);
    await table();
    expect(screen.queryByTestId("faq-list-capped")).toBeNull();
  });

  it("server báo `truncated` ⇒ theo server, không đếm hàng (#3106)", async () => {
    renderTab([faq({ id: 1 })], true);
    expect((await screen.findByTestId("faq-list-capped")).textContent).toContain("1 FAQ");
  });

  it("server báo đủ (`truncated: false`) ⇒ không ghi chú dù đúng 500 hàng", async () => {
    renderTab(Array.from({ length: 500 }, (_, i) => faq({ id: i + 1 })), false);
    await table();
    expect(screen.queryByTestId("faq-list-capped")).toBeNull();
  });
});

describe("kb-faq-excel-import R-9 — nút “Nhập từ tệp”", () => {
  const rows = [
    faq({ id: 1, source_document_id: 7, document_serving: true }),
    faq({ id: 3, source_document_id: 8, document_display_code: "VB-2026-00020",
      document_title: "Quy chế lương", document_serving: false }),
  ];

  it.each([["author"], ["lead"]])("Cấp %s thấy nút cạnh “Thêm FAQ”", async (level) => {
    vi.mocked(kbLifecycleApi.myPermissions).mockResolvedValue(
      perms({ departments: [{ department: "hr", level: level as "author" | "lead" }] }));
    renderTab(rows);
    expect(await screen.findByRole("button", { name: "Nhập từ tệp" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Thêm FAQ" })).toBeTruthy();
  });

  it("Quản trị chỉ xem ⇒ không có nút nhập ở tab lẫn ở dòng nhóm", async () => {
    vi.mocked(kbLifecycleApi.myPermissions).mockResolvedValue(perms({ admin_read_only: true }));
    renderTab(rows);
    await table();
    await screen.findByText("Chỉ xem");
    expect(screen.queryByRole("button", { name: /Nhập từ tệp|Nhập FAQ từ tệp/ })).toBeNull();
  });

  it("nút ở tab mở hộp thoại không đặt sẵn văn bản", async () => {
    renderTab(rows);
    await table();
    fireEvent.click(screen.getByRole("button", { name: "Nhập từ tệp" }));
    const dialog = await screen.findByRole("dialog", { name: "Nhập FAQ từ tệp" });
    expect((within(dialog).getByLabelText("Văn bản gốc") as HTMLSelectElement).value).toBe("");
  });

  it("nút trên dòng nhóm mở hộp thoại với đúng văn bản", async () => {
    renderTab(rows);
    await table();
    fireEvent.click(within(screen.getByTestId("faq-group-doc-8"))
      .getByRole("button", { name: /Nhập FAQ từ tệp vào văn bản VB-2026-00020/ }));
    const dialog = await screen.findByRole("dialog", { name: "Nhập FAQ từ tệp" });
    expect((within(dialog).getByLabelText("Văn bản gốc") as HTMLSelectElement).value).toBe("8");
  });
});
