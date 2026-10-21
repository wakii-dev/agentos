import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DocumentsTable } from "@/components/kb/DocumentsTable";
import { kbApi } from "@/lib/kbApi";
import type { KbDocument } from "@/lib/kbTypes";

// Giữ nhãn/parse lỗi thật, chỉ chặn phần gọi mạng (cùng cách SourcesTab.test làm).
vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return {
    ...actual,
    kbApi: { ...actual.kbApi, archiveDocument: vi.fn(), reviewOcrDocument: vi.fn() },
  };
});

function doc(over: Partial<KbDocument> = {}): KbDocument {
  return {
    id: 41, doc_code: "QĐ-2026-015", title: "Quy định nghỉ phép", status: "ready",
    effective_from: "2026-01-01", effective_to: null, object_key: "kb/fptshop/x/qd.pdf",
    mime_type: "application/pdf", error_code: null, owner_contact: "nhansu@example.com",
    supersedes_id: null, version: 1, created_at: null, updated_at: null,
    collection_name: "policy", audience: [{ kind: "all" }],
    scopes: [{ id: 12, label: "FPTShop" }], chunk_count: 7,
    ...over,
  };
}

/** Văn bản vừa OCR: chưa trả lời được tới khi người có kb.admin duyệt (R-7). */
const OCR_DOC = doc({ id: 66, title: "Nội quy lao động (scan)", status: "ocr_review", provenance: "ocr", chunk_count: 0 });

async function mockCapability(allowed: boolean) {
  const cap = await import("@/lib/useCapability");
  vi.spyOn(cap, "useCapability").mockReturnValue({ allowed, resolved: true, loading: false });
}

function renderTable(documents: KbDocument[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <DocumentsTable documents={documents} loading={false} error={null} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Tab Văn bản — hàng chờ duyệt OCR", () => {
  it("hiện nhãn “Chờ duyệt OCR” + dấu hiệu chữ do OCR", async () => {
    await mockCapability(true);
    renderTable([OCR_DOC]);

    expect(await screen.findByText("Chờ duyệt OCR")).toBeTruthy();
    expect(screen.getByText("chữ do OCR")).toBeTruthy();
  });

  it("văn bản bình thường KHÔNG bị gắn cờ OCR và vẫn dùng nút Gỡ", async () => {
    await mockCapability(true);
    renderTable([doc()]);

    expect(screen.getByText("Sẵn dùng")).toBeTruthy();
    expect(screen.queryByText("chữ do OCR")).toBeNull();
    // Nút Gỡ nay mang nhãn riêng theo dòng (một bảng có nhiều nút Gỡ — trình đọc
    // màn hình phải phân biệt được chúng).
    expect(screen.getByRole("button", { name: "Gỡ văn bản: Quy định nghỉ phép" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Duyệt văn bản OCR/ })).toBeNull();
  });

  it("chỉ người có kb.admin thấy nút Duyệt / Bỏ", async () => {
    await mockCapability(false);
    renderTable([OCR_DOC]);

    expect(await screen.findByText("Chờ duyệt OCR")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Duyệt văn bản OCR/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Bỏ văn bản OCR/ })).toBeNull();
    // Dòng ocr_review KHÔNG được rơi về nút "Gỡ" chung: chuyển trạng thái phải
    // đi qua cổng duyệt để có vết kb_gate_log (R-8).
    expect(screen.queryByRole("button", { name: /^Gỡ văn bản/ })).toBeNull();
  });

  it("bấm Duyệt gọi cổng duyệt với decision=ready (status đích của backend)", async () => {
    await mockCapability(true);
    vi.mocked(kbApi.reviewOcrDocument).mockResolvedValue({
      document: doc({ id: 66, status: "ready", provenance: "ocr" }), decision: "ready", gate_log_id: 9,
      superseded_ids: [65],   // duyệt = lúc bản trước bị cho nghỉ (TD-0374)
      self_superseded: false, // bản vừa duyệt mới hơn ⇒ nó sống, bản cũ nghỉ (TD-0375)
    });
    renderTable([OCR_DOC]);

    fireEvent.click(await screen.findByRole("button", { name: /^Duyệt văn bản OCR/ }));

    await waitFor(() => expect(kbApi.reviewOcrDocument).toHaveBeenCalledWith(66, "ready"));
    expect(kbApi.archiveDocument).not.toHaveBeenCalled();
  });

  it("bấm Bỏ gọi cổng duyệt với decision=archived (không PATCH status)", async () => {
    await mockCapability(true);
    vi.mocked(kbApi.reviewOcrDocument).mockResolvedValue({
      document: doc({ id: 66, status: "archived", provenance: "ocr" }), decision: "archived", gate_log_id: 10,
      superseded_ids: [],    // bỏ = không thay thế gì
      self_superseded: false,
    });
    renderTable([OCR_DOC]);

    fireEvent.click(await screen.findByRole("button", { name: /^Bỏ văn bản OCR/ }));

    await waitFor(() => expect(kbApi.reviewOcrDocument).toHaveBeenCalledWith(66, "archived"));
    // Cổng duyệt là đường DUY NHẤT ra khỏi ocr_review (R-8): không rơi về PATCH archive.
    expect(kbApi.archiveDocument).not.toHaveBeenCalled();
  });

  it("lỗi của cổng duyệt hiện nguyên văn lý do backend trả, không im lặng", async () => {
    await mockCapability(true);
    const { ApiError } = await import("@/lib/http");
    // Shape thật của 409 `DOCUMENT_NOT_IN_OCR_REVIEW` (routes_kb_ocr.review_ocr_document).
    vi.mocked(kbApi.reviewOcrDocument).mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({
        detail: {
          error: "DOCUMENT_NOT_IN_OCR_REVIEW", status: "ready",
          detail: "Văn bản 66 đang ở trạng thái 'ready', không phải 'ocr_review' — không có gì để duyệt.",
        },
      })),
    );
    renderTable([OCR_DOC]);

    fireEvent.click(await screen.findByRole("button", { name: /^Duyệt văn bản OCR/ }));

    expect(await screen.findByText(/không có gì để duyệt/)).toBeTruthy();
  });
});

// kb-quality-wave-2: hai trạng thái BỊ GIỮ ngoài phần trả lời. Bảng này là chỗ HR
// nhìn thấy chúng, nên nó phải nói VÌ SAO + CẦN LÀM GÌ (R-8 "hiện ra ở màn quản trị
// để HR nạp tiếp", R-12 chữ vỡ, R-17 nhánh (b) "tìm thấy ở màn quản trị").
describe("Tab Văn bản — văn bản bị giữ (chưa đầy đủ · chỉ có liên kết)", () => {
  it("R-8: “Chưa đầy đủ” nói rõ dẫn chiếu phụ lục mà không có nội dung + việc cần làm", async () => {
    await mockCapability(true);
    renderTable([doc({
      id: 70, title: "Công thức lương Khối Shop", status: "incomplete",
      error_code: "incomplete_attachment_missing", chunk_count: 1,
    })]);

    expect(await screen.findByText("Chưa đầy đủ")).toBeTruthy();
    expect(screen.getByText(/chỉ dẫn chiếu phụ lục\/biểu mẫu mà không có nội dung chi tiết/)).toBeTruthy();
    expect(screen.getByText(/Cần làm: Nạp bản ĐẦY ĐỦ/)).toBeTruthy();
    // Mã máy không còn là tất cả những gì HR nhận được.
    expect(screen.queryByText("incomplete_attachment_missing")).toBeNull();
  });

  it("R-12: chữ vỡ quá ngưỡng ⇒ hướng dẫn nạp bản PDF xuất từ Word", async () => {
    await mockCapability(true);
    renderTable([doc({
      id: 71, title: "Hướng dẫn chấm công app EHO", status: "incomplete",
      error_code: "incomplete_broken_text", chunk_count: 0,
    })]);

    expect(await screen.findByText("Chưa đầy đủ")).toBeTruthy();
    expect(screen.getByText(/bị vỡ quá nhiều/)).toBeTruthy();
    expect(screen.getByText(/Cần làm: Tải lên bản PDF xuất trực tiếp từ Word/)).toBeTruthy();
  });

  it("R-17 (b): “Chỉ có liên kết” + lý do + liên kết QMS để HR mở", async () => {
    await mockCapability(true);
    renderTable([doc({
      id: 72, title: "Quy định nghỉ phép (QMS)", status: "link_only",
      error_code: "link_fetch_auth_required", chunk_count: 0,
      external_url: "https://qms.example.com/van-ban/QD-2026-015.pdf",
      object_key: null, mime_type: null,
    })]);

    expect(await screen.findByText("Chỉ có liên kết")).toBeTruthy();
    expect(screen.getByText(/yêu cầu đăng nhập/)).toBeTruthy();
    expect(screen.getByText("https://qms.example.com/van-ban/QD-2026-015.pdf")).toBeTruthy();
  });

  it("mã lỗi CHƯA có bản dịch vẫn hiện nguyên văn — không ẩn đi", async () => {
    await mockCapability(true);
    renderTable([doc({ id: 73, status: "incomplete", error_code: "incomplete_something_new" })]);

    expect(await screen.findByText("Chưa đầy đủ")).toBeTruthy();
    expect(screen.getByText("incomplete_something_new")).toBeTruthy();
  });

  it("văn bản sẵn dùng KHÔNG bị gắn lý do giữ (không báo oan)", async () => {
    await mockCapability(true);
    renderTable([doc()]);

    expect(screen.getByText("Sẵn dùng")).toBeTruthy();
    expect(screen.queryByText(/Cần làm:/)).toBeNull();
  });
});
