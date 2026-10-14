import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqEditDialog } from "@/components/kb/FaqEditDialog";
import { kbFaqApi } from "@/lib/kbFaqApi";
import type { KbFaqDetail } from "@/lib/kbFaqTypes";

vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return { ...actual, kbFaqApi: { getFaq: vi.fn(), patchFaq: vi.fn(), createFaq: vi.fn() } };
});

const FAQ: KbFaqDetail = {
  id: 7, question: "Phụ cấp ca đêm là bao nhiêu?",
  answer: "Nhân viên làm ca đêm được phụ cấp 77.000 đồng mỗi ca.",
  answer_spans: [], paraphrases: [], section_path: "Điều 1", source_document_id: 12,
  section_id: 3, origin: "generated", status: "published", needs_review: false,
  needs_review_reason: null, effective_from: null, effective_to: null,
  published_by: "gate:v1", published_at: null, reject_reason: null, retract_reason: null,
  revision: 1, edited_by: null, edited_at: null,
  created_at: "2026-10-09T00:00:00Z", updated_at: "2026-10-09T00:00:00Z",
  has_embedding: true, doc_code: "QĐ-01",
  document_title: "Quy định", document_status: "ready", scope_ids: [2],
  unhelpful_total: 0, unhelpful_in_window: 0, retract_threshold: 3, retract_window_days: 30,
  revisions: [],
  source_section_text: "Nhân viên làm ca đêm được phụ cấp 77.000 đồng mỗi ca.",
  source_section_path: "Điều 1",
};

function renderDialog() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FaqEditDialog faqId={FAQ.id} onClose={vi.fn()} />
    </QueryClientProvider>,
  );
}

describe("Sửa FAQ — biểu mẫu chỉ mở khi đã nạp xong", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("chưa nạp xong thì KHÔNG có ô nhập để gõ (tránh bị ghi đè/nối chữ)", async () => {
    // Query treo ⇒ mô phỏng đúng khoảng thời gian dialog đã mở mà dữ liệu chưa về.
    vi.mocked(kbFaqApi.getFaq).mockReturnValue(new Promise<KbFaqDetail>(() => {}));
    renderDialog();

    expect(await screen.findByText("Đang tải FAQ…")).toBeTruthy();
    // Ô "Câu hỏi"/"Đáp án" và nút Lưu đều chưa được render ⇒ không có cửa sổ đua
    // để `useEffect` ghi đè chữ người dùng khi dữ liệu về.
    expect(screen.queryByLabelText("Câu hỏi")).toBeNull();
    expect(screen.queryByLabelText("Đáp án")).toBeNull();
    expect(screen.queryByRole("button", { name: "Lưu" })).toBeNull();
    // Vẫn đóng được dialog trong lúc chờ.
    expect(screen.getByRole("button", { name: "Huỷ" })).toBeTruthy();
  });

  it("nạp xong thì ô nhập hiện ra với nội dung của FAQ", async () => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue(FAQ);
    renderDialog();

    const question = await screen.findByLabelText("Câu hỏi");
    await waitFor(() => expect((question as HTMLInputElement).value).toBe(FAQ.question));
    expect((screen.getByLabelText("Đáp án") as HTMLTextAreaElement).value).toBe(FAQ.answer);
    expect(screen.getByRole("button", { name: "Lưu" })).toBeTruthy();
  });

  it("thêm FAQ thủ công thì mở ô nhập ngay (không có gì phải nạp)", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <FaqEditDialog faqId={null} onClose={vi.fn()} />
      </QueryClientProvider>,
    );

    expect(await screen.findByLabelText("Câu hỏi")).toBeTruthy();
    expect(screen.getByLabelText("Mã văn bản nguồn")).toBeTruthy();
    expect(kbFaqApi.getFaq).not.toHaveBeenCalled();
  });
});
