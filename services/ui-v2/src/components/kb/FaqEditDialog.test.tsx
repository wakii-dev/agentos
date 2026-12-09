import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqEditDialog } from "@/components/kb/FaqEditDialog";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { kbApi } from "@/lib/kbApi";
import { ApiError } from "@/lib/http";
import type { KbFaqDetail } from "@/lib/kbFaqTypes";

vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return {
    ...actual,
    kbFaqApi: { getFaq: vi.fn(), patchFaq: vi.fn(), createFaq: vi.fn(), approvalChain: vi.fn() },
  };
});
vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, listDocuments: vi.fn() } };
});

/** Thêm mới = `FaqAddDialog`: chỉ văn bản đủ điều kiện (BR-18) — chọn văn bản #12. */
async function pickDocument() {
  const select = await screen.findByLabelText("Văn bản gốc");
  await screen.findByRole("option", { name: /VB-2026-00012/ });
  fireEvent.change(select, { target: { value: "12" } });
}

beforeEach(() => {
  vi.mocked(kbApi.listDocuments).mockResolvedValue({
    documents: [
      { id: 12, title: "Quy định", doc_code: "QĐ-01", status: "ready", lifecycle_status: "effective",
        display_code: "VB-2026-00012", allowed_actions: ["dates", "add_faq"] },
      // Chờ duyệt OCR ⇒ server không trao `add_faq` ⇒ không có trong danh sách chọn.
      { id: 13, title: "Bản scan", doc_code: "QĐ-02", status: "ready", lifecycle_status: "ocr_review",
        display_code: "VB-2026-00013", allowed_actions: ["dates", "ocr_edit"] },
    ] as never,
    count: 2, total: 2, limit: 50, offset: 0,
  });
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
    expect(screen.getByLabelText("Văn bản gốc")).toBeTruthy();
    await screen.findByRole("option", { name: /VB-2026-00012/ });
    // BR-18: văn bản đang chờ duyệt OCR không nằm trong danh sách chọn.
    expect(screen.queryByRole("option", { name: /VB-2026-00013/ })).toBeNull();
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

    await pickDocument();
    fireEvent.change(screen.getByLabelText("Câu trả lời"), { target: { value: "Theo Điều 1." } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));

    await waitFor(() => expect(kbFaqApi.createFaq).toHaveBeenCalledWith({
      question: "công tác phí đi tỉnh tính thế nào",
      answer: "Theo Điều 1.",
      source_document_id: 12,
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
    await pickDocument();
    fireEvent.change(screen.getByLabelText("Câu trả lời"), { target: { value: "12 ngày." } });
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

// ── spec kb-doc-faq-lifecycle R-10, R-10b, R-17 ──────────────────────────────

function apiError(status: number, detail: Record<string, unknown>) {
  return new ApiError(status, "err", JSON.stringify({ detail }));
}
const GATE = {
  error: "GATE_BLOCKED", code: "GATE_BLOCKED", reason: "claim_not_in_source",
  mismatch: "88.000", message_vi: "Số 88.000 không có trong văn bản gốc.",
};

function renderEdit(allowed: string[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FaqEditDialog faqId={FAQ.id} allowedActions={allowed} onClose={vi.fn()} />
    </QueryClientProvider>,
  );
  return client;
}

describe("Sửa FAQ — phiên bản, row_version, 409, cổng bám văn bản", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue({ ...FAQ, row_version: 5, revision: 3 });
  });

  it("nói trước bản N → N+1 + hiệu lực; lưu gửi `row_version` của bản đang xem", async () => {
    vi.mocked(kbFaqApi.patchFaq).mockResolvedValue(FAQ);
    renderEdit(["edit"]);
    expect(await screen.findByText(/lưu thành bản 4/)).toBeTruthy();
    expect(screen.getByText(/Áp dụng vào tra cứu ngay/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    await waitFor(() => expect(kbFaqApi.patchFaq).toHaveBeenCalled());
    expect(vi.mocked(kbFaqApi.patchFaq).mock.calls[0][1]).toMatchObject({ row_version: 5 });
    expect(vi.mocked(kbFaqApi.patchFaq).mock.calls[0][1].override_gate).toBeUndefined();
  });

  it("giữ version đang sửa qua lần làm mới ngầm và chỉ gửi bản mới khi người dùng bấm lưu lại sau 409", async () => {
    const latest = { ...FAQ, row_version: 6, revision: 4 };
    vi.mocked(kbFaqApi.patchFaq).mockRejectedValueOnce(apiError(409, {
      error: "STALE_VERSION", code: "STALE_VERSION", edited_by: "hr.lead",
      updated_at: "2026-10-27T03:15:00Z", current_row_version: 6, message_vi: "x",
    })).mockResolvedValueOnce(latest);
    const query = renderEdit(["edit"]);
    const answer = await screen.findByLabelText("Đáp án");
    fireEvent.change(answer, { target: { value: "Bản sửa của tôi" } });

    vi.mocked(kbFaqApi.getFaq).mockResolvedValue(latest);
    await act(() => query.refetchQueries({ queryKey: ["kb", "faq", FAQ.id] }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));

    expect(await screen.findByText(/Đã được hr\.lead xử lý lúc/)).toBeTruthy();
    expect(kbFaqApi.patchFaq).toHaveBeenCalledTimes(1);
    expect(kbFaqApi.patchFaq).toHaveBeenNthCalledWith(1, FAQ.id,
      expect.objectContaining({ row_version: 5, answer: "Bản sửa của tôi" }));
    expect((screen.getByLabelText("Đáp án") as HTMLTextAreaElement).value).toBe("Bản sửa của tôi");

    await screen.findByText(/lưu thành bản 5/);
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    await waitFor(() => expect(kbFaqApi.patchFaq).toHaveBeenNthCalledWith(2, FAQ.id,
      expect.objectContaining({ row_version: 6, answer: "Bản sửa của tôi" })));
  });

  it("không gửi PATCH khi API không trả row_version", async () => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue({ ...FAQ, row_version: undefined });
    renderEdit(["edit"]);
    await screen.findByLabelText("Đáp án");
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));

    expect(await screen.findByText(/Không lưu được FAQ/)).toBeTruthy();
    expect(kbFaqApi.patchFaq).not.toHaveBeenCalled();
  });

  it("422 cổng chặn + có `override_gate` ⇒ bắt lý do rồi gửi lại kèm vượt cổng", async () => {
    vi.mocked(kbFaqApi.patchFaq)
      .mockRejectedValueOnce(apiError(422, GATE)).mockResolvedValueOnce(FAQ);
    renderEdit(["edit", "override_gate"]);
    fireEvent.click(await screen.findByRole("button", { name: "Lưu" }));

    expect(await screen.findByText(/Chỗ lệch/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Vượt cổng & lưu" }));
    expect(await screen.findByText("Nhập lý do vượt cổng.")).toBeTruthy();
    expect(kbFaqApi.patchFaq).toHaveBeenCalledTimes(1);

    fireEvent.change(screen.getByLabelText(/Lý do vượt cổng/), { target: { value: "OCR sai số" } });
    fireEvent.click(screen.getByRole("button", { name: "Vượt cổng & lưu" }));
    await waitFor(() => expect(kbFaqApi.patchFaq).toHaveBeenCalledTimes(2));
    expect(vi.mocked(kbFaqApi.patchFaq).mock.calls[1][1]).toMatchObject({
      override_gate: true, override_reason: "OCR sai số", row_version: 5,
    });
  });

  it("#2749 — vượt cổng mà server vẫn chặn ⇒ có câu lỗi, không đứng im", async () => {
    vi.mocked(kbFaqApi.patchFaq).mockRejectedValue(apiError(422, GATE));
    renderEdit(["edit", "override_gate"]);
    fireEvent.click(await screen.findByRole("button", { name: "Lưu" }));
    await screen.findByText(/Chỗ lệch/);
    // Lần lưu thường bị chặn: khối cổng chặn đã nói đủ, không thêm câu lỗi.
    expect(screen.queryByText(/vẫn chặn sau khi vượt cổng/)).toBeNull();

    fireEvent.change(screen.getByLabelText(/Lý do vượt cổng/), { target: { value: "OCR sai số" } });
    fireEvent.click(screen.getByRole("button", { name: "Vượt cổng & lưu" }));
    await waitFor(() => expect(kbFaqApi.patchFaq).toHaveBeenCalledTimes(2));
    expect(vi.mocked(kbFaqApi.patchFaq).mock.calls[1][1]).toMatchObject({ override_gate: true });
    expect(await screen.findByText(/vẫn chặn sau khi vượt cổng/)).toBeTruthy();
  });

  it("422 cổng chặn + KHÔNG có `override_gate` (Cấp 1) ⇒ không có ô vượt cổng", async () => {
    vi.mocked(kbFaqApi.patchFaq).mockRejectedValue(apiError(422, GATE));
    renderEdit(["edit"]);
    fireEvent.click(await screen.findByRole("button", { name: "Lưu" }));

    expect(await screen.findByText(/Chỉ Trưởng bộ phận/)).toBeTruthy();
    expect(screen.queryByLabelText(/Lý do vượt cổng/)).toBeNull();
  });
});

describe("Thêm FAQ — nghi trùng không chặn", () => {
  beforeEach(() => vi.clearAllMocks());

  it("lưu xong có `warnings[]` ⇒ báo nghi trùng + trạng thái server trả", async () => {
    vi.mocked(kbFaqApi.createFaq).mockResolvedValue({
      ...FAQ, id: 77, status: "candidate",
      warnings: [{ code: "NEAR_DUPLICATE", faq_id: 9, message_vi: "Gần giống FAQ #9" }],
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <FaqEditDialog faqId={null} onClose={vi.fn()} />
      </QueryClientProvider>,
    );
    fireEvent.change(await screen.findByLabelText("Câu hỏi"), { target: { value: "Phép năm?" } });
    await pickDocument();
    fireEvent.change(screen.getByLabelText("Câu trả lời"), { target: { value: "12 ngày." } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));

    expect(await screen.findByText(/Nghi trùng: Gần giống FAQ #9/)).toBeTruthy();
    expect(screen.getByText("Chờ duyệt")).toBeTruthy();
  });
});

describe("Sửa FAQ — dấu hiệu 'đủ các mức' (#2789)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("answer_levels=full_block ⇒ khung mục nguồn hiện nhãn 'Đáp án đủ các mức theo bảng nguồn'", async () => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue({ ...FAQ, answer_levels: "full_block" });
    renderDialog();
    expect(await screen.findByText("Đáp án đủ các mức theo bảng nguồn")).toBeTruthy();
  });

  it("answer_levels=over_cap ⇒ ghi chú cho HR", async () => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue({ ...FAQ, answer_levels: "over_cap" });
    renderDialog();
    expect(await screen.findByText(/bảng quá dài để chép đủ/)).toBeTruthy();
  });

  it.each([
    ["single_row", /câu hỏi chưa nêu dòng đó/],
    ["partial", /chỉ có một phần các mức/],
    ["prose", /câu nguồn nêu nhiều mức/],
    ["section_levels", /Mục văn bản nguồn có nhiều mức khác nhau/],
  ] as const)("answer_levels=%s ⇒ ghi chú riêng cho HR", async (state, text) => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue({ ...FAQ, answer_levels: state });
    renderDialog();
    expect(await screen.findByText(text)).toBeTruthy();
  });

  it("answer_levels vắng ⇒ không hiện nhãn mức", async () => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue(FAQ);
    renderDialog();
    await screen.findByLabelText("Câu hỏi");
    expect(screen.queryByText("Đáp án đủ các mức theo bảng nguồn")).toBeNull();
    expect(screen.queryByText(/chỉ có một mức/)).toBeNull();
  });
});
