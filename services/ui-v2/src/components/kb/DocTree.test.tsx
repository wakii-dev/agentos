/**
 * Cây Văn bản → FAQ (spec kb-doc-faq-lifecycle R-20, R-21, R-5, R-2) qua `DocumentsTab`,
 * trên SỰ THẬT của server (S4c-BE): `faq_counts` cho số đếm (không đọc FAQ để đếm),
 * `review_state` / `display_code` cho FAQ, `allowed_actions` cho nút, bộ lọc vòng đời đi
 * vào query `GET /kb/documents`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { DocumentsTab } from "@/components/kb/DocumentsTab";
import { kbApi } from "@/lib/kbApi";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import type { KbDocumentFaqCounts, KbLifecycleDocument } from "@/lib/kbDocTypes";

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return {
    ...actual,
    kbApi: { ...actual.kbApi, listDocuments: vi.fn(), listScopes: vi.fn(), listCategories: vi.fn() },
  };
});
vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return {
    ...actual,
    kbFaqApi: { ...actual.kbFaqApi, listFaq: vi.fn(), approvalChain: vi.fn(), listApprovalStages: vi.fn() },
  };
});
vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return {
    ...actual,
    kbLifecycleApi: { ...actual.kbLifecycleApi, listCancelReasons: vi.fn(), myPermissions: vi.fn() },
  };
});

const counts = (over: Partial<KbDocumentFaqCounts> = {}): KbDocumentFaqCounts => ({
  open: 1, pending: 0, approved: 1, cancelled: 1, removed: 0, unresolved: 0, served: 1, total: 3, ...over,
});

function doc(over: Partial<KbLifecycleDocument> = {}): KbLifecycleDocument {
  return {
    id: 12, doc_code: "QĐ-12", title: "Quy định công tác phí", status: "ready",
    effective_from: "2026-01-01", effective_to: null, object_key: null, mime_type: null,
    error_code: null, owner_contact: null, supersedes_id: null, version: 1, created_at: null,
    updated_at: null, collection_name: "policy", audience: [], scopes: [], chunk_count: 5,
    category_id: 1, category_slug: "human-resources", category_label: "Nhân sự",
    lifecycle_status: "effective", serving: true, display_code: "VB-2026-00012", row_version: 1,
    allowed_actions: ["dates", "add_faq"], faq_counts: counts(),
    ...over,
  } as KbLifecycleDocument;
}

function faq(over: Partial<KbFaq> = {}): KbFaq {
  return {
    id: 100, question: "Phụ cấp lưu trú bao nhiêu?", answer: "200.000 đồng/ngày.",
    answer_spans: [], paraphrases: [], section_path: "Điều 2", source_document_id: 12,
    section_id: 1, origin: "generated", status: "published", needs_review: false,
    needs_review_reason: null, effective_from: null, effective_to: null, published_by: null,
    published_at: null, reject_reason: null, retract_reason: null, revision: 1, edited_by: null,
    edited_at: null, created_at: "2026-10-01T00:00:00Z", updated_at: "2026-10-01T00:00:00Z",
    has_embedding: true, doc_code: "QĐ-12", document_title: "Quy định công tác phí",
    document_status: "ready", scope_ids: null, unhelpful_total: 0, category_slug: "human-resources",
    display_seq: 1, row_version: 2, origin_kind: "AI", allowed_actions: [],
    review_state: "approved", display_code: "VB-2026-00012-F001", ...over,
  };
}

function setup(docs: KbLifecycleDocument[], faqsByDoc: Record<number, KbFaq[]>, mineTotal = 0) {
  vi.mocked(kbApi.listDocuments).mockImplementation(async (f) => (f?.needs_my_review && f.limit === 1
    ? { documents: [], count: 0, total: mineTotal, limit: 1, offset: 0 }
    : { documents: docs, count: docs.length, total: docs.length, limit: 25, offset: 0 }));
  vi.mocked(kbFaqApi.listFaq).mockImplementation(async (f) => ({
    faq: faqsByDoc[f?.document_id ?? 0] ?? [], retract_threshold: 3, retract_window_days: 30,
  }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><DocumentsTab /></MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Bộ lọc của lần gọi trang văn bản gần nhất (bỏ lần đếm "Cần tôi duyệt" limit=1). */
function lastPageFilters() {
  const calls = vi.mocked(kbApi.listDocuments).mock.calls.filter(([f]) => f?.limit !== 1);
  return calls[calls.length - 1]?.[0];
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listScopes).mockResolvedValue([]);
  vi.mocked(kbApi.listCategories).mockResolvedValue({ categories: [], count: 0, statuses: [] });
  vi.mocked(kbLifecycleApi.myPermissions).mockResolvedValue({
    source: "groups", departments: [{ department: "hr", level: "author" }], admin_read_only: false,
    notice: "Quyền lấy từ hệ thống định danh.",
  });
  vi.mocked(kbLifecycleApi.listCancelReasons).mockResolvedValue({
    reasons: [], total: 0, statuses: [], seeded_codes: [], always_active: "KHAC",
  });
});

const FAQS = [
  faq({ id: 100, display_seq: 1, status: "published" }),
  faq({ id: 101, display_seq: 2, status: "candidate", approval_stage_id: 1, review_state: "open",
    display_code: "VB-2026-00012-F002",
    question: "Đi máy bay khi nào?", allowed_actions: ["approve", "edit", "cancel"] }),
  faq({ id: 102, display_seq: 3, status: "rejected", cancel_reason_code: "SAI_SO_LIEU",
    review_state: "cancelled", display_code: "VB-2026-00012-F003", question: "Câu đã huỷ" }),
];

describe("R-20 — dòng văn bản (số đếm của server, không đọc FAQ)", () => {
  it("trạng thái vòng đời, đang tra cứu + FAQ phục vụ, đếm theo trạng thái từ faq_counts", async () => {
    setup([doc({ faq_counts: counts({ approved: 4, served: 3, open: 2, cancelled: 1, total: 7 }) })], { 12: FAQS });
    const row = await screen.findByTestId("doc-row-12");

    expect(within(row).getByText("Hiệu lực")).toBeTruthy();
    expect(within(row).getByText(/VB-2026-00012/)).toBeTruthy();
    expect(within(row).getByText("3 FAQ phục vụ")).toBeTruthy();
    expect(within(row).getByTitle("Đã duyệt").textContent).toContain("4");
    expect(within(row).getByTitle("Mở").textContent).toContain("2");
    expect(within(row).getByTitle("Huỷ").textContent).toContain("1");
    // Không có lần đọc FAQ nào để đếm (bỏ N+1).
    expect(kbFaqApi.listFaq).not.toHaveBeenCalled();
    expect(kbFaqApi.approvalChain).not.toHaveBeenCalled();
  });

  it("đang tra cứu mà 0 FAQ phục vụ ⇒ cảnh báo “cần xử lý”", async () => {
    setup([doc({ faq_counts: counts({ approved: 0, served: 0 }) })], {});
    expect(await screen.findByText(/0 FAQ phục vụ — cần xử lý/)).toBeTruthy();
  });

  it("FAQ ở chuỗi duyệt mơ hồ ⇒ nói rõ, không đoán Mở / Chờ duyệt", async () => {
    setup([doc({ faq_counts: counts({ unresolved: 2 }) })], {});
    expect(await screen.findByText(/2 FAQ chờ duyệt ở chuỗi duyệt chưa xác định/)).toBeTruthy();
  });

  it("văn bản trạng thái cuối bị ẩn mặc định; bỏ chọn thì hiện", async () => {
    setup([doc(), doc({ id: 13, title: "Văn bản đã gỡ", lifecycle_status: "removed", serving: false })], {});
    await screen.findByTestId("doc-row-12");
    expect(screen.queryByTestId("doc-row-13")).toBeNull();

    fireEvent.click(screen.getByLabelText("Ẩn văn bản ở trạng thái cuối"));
    expect(await screen.findByTestId("doc-row-13")).toBeTruthy();
  });

  it("nút trên dòng = allowed_actions: Sửa ngày (compact) + Thêm FAQ; không có ⇒ không nút", async () => {
    setup([doc(), doc({ id: 14, display_code: "VB-2026-00014", allowed_actions: [] })], {});
    const row = await screen.findByTestId("doc-row-12");
    expect(within(row).getByRole("button", { name: /^Sửa ngày hiệu lực/ })).toBeTruthy();
    expect(within(row).queryByRole("button", { name: /^Gỡ văn bản/ })).toBeNull();
    expect(within(row).getByRole("button", { name: "Thêm FAQ vào VB-2026-00012" })).toBeTruthy();
    const other = screen.getByTestId("doc-row-14");
    expect(within(other).queryByRole("button", { name: /Sửa ngày|Thêm FAQ/ })).toBeNull();
  });
});

describe("R-20 — bộ lọc vòng đời đi vào query của server", () => {
  it("trạng thái văn bản, tra cứu, phòng ban, “Thiếu FAQ” ⇒ tham số GET /kb/documents, về trang đầu", async () => {
    vi.mocked(kbApi.listCategories).mockResolvedValue({
      categories: [{ id: 1, shared: false, slug: "hr-policy", label: "HR", ord: 1, status: "active",
        owner_department_slug: "hr" } as never], count: 1, statuses: [],
    });
    setup([doc()], {});
    await screen.findByTestId("doc-row-12");

    fireEvent.change(screen.getByLabelText("Trạng thái văn bản"), { target: { value: "ocr_review" } });
    await waitFor(() => expect(lastPageFilters()?.lifecycle_status).toBe("ocr_review"));
    fireEvent.change(screen.getByLabelText("Đang tra cứu"), { target: { value: "no" } });
    await waitFor(() => expect(lastPageFilters()?.serving).toBe(false));
    await screen.findByRole("option", { name: "hr" });
    fireEvent.change(screen.getByLabelText("Phòng ban"), { target: { value: "hr" } });
    await waitFor(() => expect(lastPageFilters()?.department).toBe("hr"));
    fireEvent.click(screen.getByTestId("quick-empty"));
    await waitFor(() => expect(lastPageFilters()?.empty_faq_warning).toBe(true));
    expect(lastPageFilters()?.offset).toBe(0);
  });
});

describe("R-20 / R-21 — mở rộng ra FAQ (review_state + display_code của server)", () => {
  it("chỉ văn bản được mở mới đọc FAQ; mã, trạng thái R-2 và nút theo server", async () => {
    setup([doc(), doc({ id: 15, display_code: "VB-2026-00015" })], { 12: FAQS });
    fireEvent.click(await screen.findByRole("button", { name: "Mở FAQ của VB-2026-00012" }));

    const open = await screen.findByTestId("tree-faq-row-101");
    expect(kbFaqApi.listFaq).toHaveBeenCalledTimes(1);
    expect(kbFaqApi.listFaq).toHaveBeenCalledWith({ document_id: 12, limit: 500 });
    expect(within(open).getByText("VB-2026-00012-F002")).toBeTruthy();
    expect(within(open).getByText("Mở")).toBeTruthy();
    expect(within(open).getByRole("button", { name: "Duyệt FAQ #101" })).toBeTruthy();
    expect(within(open).getByRole("button", { name: "Huỷ FAQ #101" })).toBeTruthy();

    const cancelled = screen.getByTestId("tree-faq-row-102");
    expect(within(cancelled).getByText("Huỷ")).toBeTruthy();
    expect(within(cancelled).queryAllByTestId(/^faq-action-/)).toHaveLength(0);
  });

  it("FAQ chưa có mã ⇒ nói rõ, không hiện id nội bộ", async () => {
    setup([doc()], { 12: [faq({ id: 100, display_code: null })] });
    fireEvent.click(await screen.findByRole("button", { name: "Mở FAQ của VB-2026-00012" }));
    const row = await screen.findByTestId("tree-faq-row-100");
    expect(within(row).getByText("FAQ chưa có mã")).toBeTruthy();
    expect(within(row).queryByText("#100")).toBeNull();
  });

  it("chip “Cần tôi duyệt”: số từ server, bật ⇒ needs_my_review + chỉ FAQ server cho duyệt", async () => {
    setup([doc()], { 12: FAQS }, 4);
    const chip = await screen.findByTestId("quick-mine");
    await waitFor(() => expect(chip.textContent).toContain("4"));

    fireEvent.click(chip);
    await waitFor(() => expect(lastPageFilters()?.needs_my_review).toBe(true));
    expect(await screen.findByTestId("tree-faq-row-101")).toBeTruthy();
    expect(screen.queryByTestId("tree-faq-row-100")).toBeNull();
  });

  it("lọc trạng thái FAQ = Huỷ ⇒ chỉ FAQ Huỷ (theo review_state)", async () => {
    setup([doc()], { 12: FAQS });
    await screen.findByTestId("doc-row-12");
    fireEvent.change(screen.getByLabelText("Trạng thái FAQ"), { target: { value: "cancelled" } });

    expect(await screen.findByTestId("tree-faq-row-102")).toBeTruthy();
    expect(screen.queryByTestId("tree-faq-row-101")).toBeNull();
  });

  it("lọc trạng thái FAQ ⇒ văn bản không có FAQ trạng thái đó (faq_counts = 0) bị ẩn, không đọc FAQ của nó", async () => {
    setup([doc(), doc({ id: 16, display_code: "VB-2026-00016", faq_counts: counts({ cancelled: 0 }) })],
      { 12: FAQS });
    await screen.findByTestId("doc-row-16");
    fireEvent.change(screen.getByLabelText("Trạng thái FAQ"), { target: { value: "cancelled" } });
    await screen.findByTestId("tree-faq-row-102");
    expect(screen.queryByTestId("doc-row-16")).toBeNull();
    expect(kbFaqApi.listFaq).not.toHaveBeenCalledWith(expect.objectContaining({ document_id: 16 }));
  });
});
