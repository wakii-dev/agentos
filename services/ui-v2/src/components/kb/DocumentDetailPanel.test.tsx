import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { DocumentDetailPanel } from "@/components/kb/DocumentDetailPanel";
import { kbApi } from "@/lib/kbApi";
import { kbFaqApi } from "@/lib/kbFaqApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import type { KbLifecycleDocumentDetail } from "@/lib/kbDocTypes";
import type { DocView } from "@/lib/kbDocLabels";

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return {
    ...actual,
    kbApi: { ...actual.kbApi, getDocument: vi.fn(), documentContent: vi.fn(), documentSource: vi.fn() },
  };
});
vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return { ...actual, kbFaqApi: { ...actual.kbFaqApi, listFaq: vi.fn() } };
});

function doc(over: Partial<KbLifecycleDocumentDetail> = {}): KbLifecycleDocumentDetail {
  return {
    id: 41, doc_code: "QĐ-2026-015", title: "Quy định nghỉ phép", status: "ready",
    effective_from: "2026-01-01", effective_to: null, object_key: null, mime_type: "application/pdf",
    error_code: null, owner_contact: null, supersedes_id: null, version: 1, created_at: null,
    updated_at: null, collection_name: "policy", audience: [{ kind: "all" }], scopes: [], chunk_count: 7,
    category_label: "Nhân sự", lifecycle_status: "effective", serving: true, display_code: "VB-2026-00041",
    row_version: 2, allowed_actions: ["dates", "remove", "add_faq"],
    faq_counts: { open: 1, pending: 0, approved: 2, cancelled: 3, removed: 0, blocked: 0, unresolved: 0, served: 2, total: 6 },
    processing: { chunk_count: 7, section_count: 2, provenance: null, status: "ready", faq_total: 6, faq_published: 2, faq_candidate: 1 },
    ...over,
  };
}

function faq(id: number, over: Partial<KbFaq>): KbFaq {
  return {
    id, question: `Câu ${id}?`, answer: "Trả lời.", answer_spans: [], paraphrases: [], section_path: "Điều 1",
    source_document_id: 41, section_id: null, origin: "generated", status: "published", needs_review: false,
    needs_review_reason: null, effective_from: null, effective_to: null, published_by: "gate:v3", published_at: null,
    reject_reason: null, retract_reason: null, revision: 1, edited_by: null, edited_at: null, created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:00Z", has_embedding: true, doc_code: null, document_title: null, document_status: "ready",
    scope_ids: [], unhelpful_total: 0, origin_kind: "AI", ...over,
  };
}

function renderPanel(view: DocView = "info") {
  const onView = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <DocumentDetailPanel documentId={41} categories={[]} view={view} onView={onView} onBack={vi.fn()} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { onView };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.getDocument).mockResolvedValue(doc());
  vi.mocked(kbApi.documentContent).mockResolvedValue({
    document_id: 41, sections: [], count: 0, limit: 10, offset: 0, total: 0, chunk_total: 0,
  });
  vi.mocked(kbFaqApi.listFaq).mockResolvedValue({
    faq: [
      faq(1, { review_state: "approved" }),
      faq(2, { review_state: "approved", origin_kind: "MANUAL_AUTHOR" }),
      faq(3, { review_state: "cancelled", cancel_level: "CAP_1", cancel_by: "AUTHOR" }),
      faq(4, { review_state: "cancelled", cancel_level: "CAP_2", cancel_by: "LEAD" }),
      faq(5, { review_state: "cancelled", cancel_level: "CAP_2", cancel_by: "LEAD" }),
      faq(6, { review_state: "open" }),
    ],
    retract_threshold: 3, retract_window_days: 30,
  });
});

describe("R-49 — trang chi tiết văn bản", () => {
  it("3 tab con Thông tin / Bản gốc / Nội dung đã trích; bấm ⇒ báo tab cho nơi giữ URL", async () => {
    const { onView } = renderPanel();
    const tabs = await screen.findAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["Thông tin", "Bản gốc", "Nội dung đã trích"]);
    fireEvent.click(screen.getByRole("tab", { name: "Nội dung đã trích" }));
    expect(onView).toHaveBeenCalledWith("content");
  });

  it("số FAQ theo trạng thái: Huỷ bởi Cấp 1 / Cấp 2 tách riêng, FAQ thêm lẻ, tỷ lệ huỷ", async () => {
    renderPanel();
    const stats = await screen.findByTestId("doc-detail-stats");
    const value = (label: string) => within(stats).getByText(label).nextElementSibling?.textContent;
    await waitFor(() => expect(value("Huỷ bởi Cấp 1")).toBe("1"));
    expect(value("Huỷ bởi Cấp 2")).toBe("2");
    expect(value("FAQ thêm lẻ")).toBe("1");
    // 3 huỷ / (2 duyệt + 3 huỷ) = 60 %.
    expect(value("Tỷ lệ huỷ")).toBe("60%");
    expect(kbFaqApi.listFaq).toHaveBeenCalledWith({ document_id: 41, limit: 500 });
  });

  it("v2: không có “Ngừng hiệu lực” / “Không khai hiệu lực”; có Gỡ văn bản + Sửa ngày hiệu lực", async () => {
    renderPanel();
    expect(await screen.findByRole("button", { name: /^Gỡ văn bản/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Sửa ngày hiệu lực/ })).toBeTruthy();
    expect(screen.queryByText(/Ngừng hiệu lực/)).toBeNull();
    expect(screen.queryByText(/Không khai hiệu lực/)).toBeNull();
  });

  it("R-29: “Xử lý một phần” là ghi chú cảnh báo (Hoàn tất kèm cảnh báo), có số trang + số bảng", async () => {
    vi.mocked(kbApi.getDocument).mockResolvedValue(doc({
      processing_warning: { pages_unextracted: 2, figures_unextracted: 0, tables_quarantined: 1 },
    }));
    renderPanel();
    const note = await screen.findByText(/Xử lý một phần — 1 bảng bị giữ · 2 trang không trích được chữ/);
    expect(note.textContent).toMatch(/vẫn được coi là xử lý Hoàn tất/);
    expect(within(note).getByRole("button", { name: /Xem ở tab Bảng bị giữ/ })).toBeTruthy();
    // Chỉ có bảng bị giữ + số trang, không có danh sách vị trí ⇒ không hiện bước tiếp theo.
    expect(screen.queryByText(/^Bước tiếp theo/)).toBeNull();
  });

  it("#2780: lưu đồ trong trang có chữ ⇒ cảnh báo ghi trang, mục, nguyên nhân + bước tiếp theo", async () => {
    vi.mocked(kbApi.getDocument).mockResolvedValue(doc({
      processing_warning: {
        pages_unextracted: 0, figures_unextracted: 1, tables_quarantined: 0,
        unread_parts: [{
          kind: "figure", page: 1, section_path: "Mục 4", after: "Các bước thực hiện theo lưu đồ dưới đây:",
        }],
      },
    }));
    renderPanel();
    expect(await screen.findByText(/Xử lý một phần — 1 hình \(lưu đồ, sơ đồ, ảnh chụp\) chưa đọc được/))
      .toBeTruthy();
    const list = screen.getByTestId("doc-unread-parts");
    expect(list.textContent).toBe(
      "Trang 1 · Mục 4 · ngay sau dòng “Các bước thực hiện theo lưu đồ dưới đây:” — nội dung trong hình không được đọc thành chữ",
    );
    expect(screen.getByText(/^Bước tiếp theo với hình: tải lên lại bản đã chuyển nội dung hình thành chữ/)).toBeTruthy();
  });

  it("R-30: văn bản chờ duyệt OCR, đang ở tab Thông tin ⇒ chỉ có “Đọc nội dung để duyệt OCR”", async () => {
    vi.mocked(kbApi.getDocument).mockResolvedValue(doc({
      lifecycle_status: "ocr_review", serving: false, allowed_actions: ["ocr_approve", "ocr_reject"],
    }));
    const { onView } = renderPanel("info");
    fireEvent.click(await screen.findByRole("button", { name: /^Đọc nội dung để duyệt OCR/ }));
    expect(onView).toHaveBeenCalledWith("content");
    expect(screen.queryByRole("button", { name: /^Duyệt văn bản OCR/ })).toBeNull();
  });

  it("R-30: ở tab Nội dung đã trích ⇒ bộ duyệt OCR, không còn nút “đọc để duyệt”", async () => {
    vi.mocked(kbApi.getDocument).mockResolvedValue(doc({
      lifecycle_status: "ocr_review", serving: false, allowed_actions: ["ocr_approve", "ocr_reject"],
    }));
    renderPanel("content");
    expect(await screen.findByRole("button", { name: /^Duyệt văn bản OCR/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Từ chối duyệt OCR/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Đọc nội dung để duyệt OCR/ })).toBeNull();
  });
});
