import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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

describe("R-26b — tạo FAQ từ một câu chưa trả lời", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  /** Mở form THÊM MỚI kèm câu hỏi điền sẵn + id dòng backlog. */
  function renderPrefilled() {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <FaqEditDialog
          faqId={null}
          defaultQuestion="công tác phí đi tỉnh tính thế nào"
          sourceUnansweredId={42}
          onClose={vi.fn()}
        />
      </QueryClientProvider>,
    );
  }

  it("câu hỏi được điền sẵn nhưng VẪN sửa được (gợi ý, không phải khoá)", async () => {
    renderPrefilled();

    const question = await screen.findByLabelText("Câu hỏi");
    expect((question as HTMLInputElement).value).toBe("công tác phí đi tỉnh tính thế nào");

    fireEvent.change(question, { target: { value: "công tác phí đi tỉnh" } });
    expect((screen.getByLabelText("Câu hỏi") as HTMLInputElement).value).toBe("công tác phí đi tỉnh");
  });

  it("nói rõ FAQ mới phải qua chuỗi duyệt mới hết nằm trong backlog", async () => {
    renderPrefilled();

    expect(await screen.findByText(/Tạo từ câu chưa trả lời #42/)).toBeTruthy();
    expect(screen.getByText(/sau khi FAQ qua bước duyệt cuối/)).toBeTruthy();
  });

  it("lưu ⇒ gửi `source_unanswered_id` để backend nối FAQ với dòng backlog", async () => {
    vi.mocked(kbFaqApi.createFaq).mockResolvedValue({ ...FAQ, id: 101 });
    renderPrefilled();

    fireEvent.change(await screen.findByLabelText("Mã văn bản nguồn"), { target: { value: "12" } });
    fireEvent.change(screen.getByLabelText("Đáp án"), { target: { value: "Theo Điều 1." } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));

    await waitFor(() => expect(kbFaqApi.createFaq).toHaveBeenCalledWith({
      question: "công tác phí đi tỉnh tính thế nào",
      answer: "Theo Điều 1.",
      source_document_id: 12,
      paraphrases: [],
      source_unanswered_id: 42,
    }));
  });

  it("thêm FAQ thường (không từ backlog) KHÔNG gửi `source_unanswered_id`", async () => {
    vi.mocked(kbFaqApi.createFaq).mockResolvedValue({ ...FAQ, id: 102 });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <FaqEditDialog faqId={null} onClose={vi.fn()} />
      </QueryClientProvider>,
    );

    fireEvent.change(await screen.findByLabelText("Câu hỏi"), { target: { value: "Phép năm?" } });
    fireEvent.change(screen.getByLabelText("Mã văn bản nguồn"), { target: { value: "12" } });
    fireEvent.change(screen.getByLabelText("Đáp án"), { target: { value: "12 ngày." } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));

    await waitFor(() => expect(kbFaqApi.createFaq).toHaveBeenCalled());
    expect(vi.mocked(kbFaqApi.createFaq).mock.calls[0][0].source_unanswered_id).toBeUndefined();
    expect(screen.queryByText(/Tạo từ câu chưa trả lời/)).toBeNull();
  });
});

/**
 * R-5 — tiêu đề "Mục văn bản nguồn" đọc `source_section_label` (nhãn của mục ĐÃ
 * RESOLVE, `_kb_faq_db.detail`), không phải `source_section_path` thô. Đổi lại về
 * `source_section_path` ⇒ test này đỏ vì "dòng 154" hiện trên màn Sửa FAQ.
 */
describe("R-5 — màn Sửa FAQ hiện nhãn mục nguồn của API", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("hiện `source_section_label`, KHÔNG hiện toạ độ ô", async () => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue({
      ...FAQ,
      source_section_path: "Bảng phụ cấp › Bảng phụ cấp · dòng 154",
      source_section_label: "Bảng phụ cấp",
    });
    renderDialog();

    expect(await screen.findByText(/Mục văn bản nguồn · Bảng phụ cấp/)).toBeTruthy();
    expect(screen.queryByText(/dòng 154/)).toBeNull();
  });

  it("THIẾU khoá (backend trước đợt này) ⇒ rơi về đường dẫn nhưng vẫn sạch toạ độ", async () => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue({
      ...FAQ, source_section_path: "Bảng phụ cấp · dòng 154", source_section_label: undefined,
    });
    renderDialog();

    expect(await screen.findByText(/Mục văn bản nguồn · Bảng phụ cấp/)).toBeTruthy();
    expect(screen.queryByText(/dòng 154/)).toBeNull();
  });
});
