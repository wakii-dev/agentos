import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DocumentUploadForm } from "@/components/kb/DocumentUploadForm";
import { kbApi } from "@/lib/kbApi";
import type { KbIngestJob, KbScope } from "@/lib/kbTypes";
import type { KbCategory, KbDocumentLinkResult } from "@/lib/kbDocTypes";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    uploadDocument: vi.fn(), getJob: vi.fn(),
    // R-7 (ô tìm văn bản thay thế) + R-12 (gán danh mục ở bước 2).
    listDocuments: vi.fn(), patchDocument: vi.fn(),
    // R-17 — tạo văn bản bằng liên kết QMS (hai nhánh).
    createDocumentFromLink: vi.fn(),
    // R-30 — đề xuất danh mục bằng AI (HITL, 0 auto-apply).
    suggestCategory: vi.fn(),
  },
}));

const SCOPES: KbScope[] = [
  { id: 12, shared: false, business_unit: "pharmacy", label: "Long Châu · Nhà thuốc",
    aliases: [], source_department_codes: [], status: "active" },
  { id: 13, shared: false, business_unit: "vaccine", label: "Long Châu · Vaccine",
    aliases: [], source_department_codes: [], status: "active" },
];

const CATEGORIES: KbCategory[] = [
  { id: 1, shared: true, slug: "human-resources", label: "Nhân sự", ord: 10, status: "active" },
];

function renderForm() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onIngested = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <DocumentUploadForm scopes={SCOPES} categories={CATEGORIES} onIngested={onIngested} />
    </QueryClientProvider>,
  );
  return { onIngested };
}

function pickFile() {
  fireEvent.change(screen.getByLabelText("Tệp văn bản"), {
    target: { files: [new File(["x"], "qd.pdf", { type: "application/pdf" })] },
  });
}

function submit() {
  fireEvent.click(screen.getByRole("button", { name: "Tải lên" }));
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.getJob).mockResolvedValue({
    job_id: "job_1", document_id: 41, status: "ready",
    error_code: null, filename: "qd.pdf", title: "Quy định", created_at: null,
  });
});

describe("Quản trị kho văn bản — biểu mẫu tải lên", () => {
  it("chặn gửi khi chưa chọn phạm vi áp dụng", async () => {
    renderForm();
    pickFile();
    submit();

    expect(await screen.findByText("Chọn ít nhất một phạm vi áp dụng.")).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("chặn gửi khi chưa chọn tệp", async () => {
    renderForm();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    submit();

    expect(await screen.findByText("Chọn tệp văn bản (PDF, DOCX, MD/TXT) trước khi tải lên.")).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  // BR-07 (spec kb-doc-faq-lifecycle R-13): hết hiệu lực phải SAU hiệu lực (bằng = chặn).
  it("chặn gửi khi ngày hết hiệu lực không sau ngày hiệu lực (BR-07)", async () => {
    renderForm();
    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    fireEvent.change(screen.getByLabelText("Hiệu lực từ"), { target: { value: "2999-03-01" } });
    fireEvent.change(screen.getByLabelText("Hết hiệu lực"), { target: { value: "2999-03-01" } });
    submit();

    expect(await screen.findByText("Ngày hết hiệu lực phải sau ngày hiệu lực.")).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("chặn gửi khi ngày hết hiệu lực ≤ hôm nay (BR-07)", async () => {
    renderForm();
    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    fireEvent.change(screen.getByLabelText("Hết hiệu lực"), { target: { value: "2020-01-01" } });
    submit();

    expect(await screen.findByText("Ngày hết hiệu lực phải sau hôm nay.")).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("nhận ngày hiệu lực ở quá khứ (BR-07)", async () => {
    vi.mocked(kbApi.uploadDocument).mockResolvedValue({
      document_id: null, job_id: "job_1", status: "processing",
    });
    renderForm();
    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    fireEvent.change(screen.getByLabelText("Hiệu lực từ"), { target: { value: "2020-01-01" } });
    await act(async () => {
      submit();
    });

    expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({ effective_from: "2020-01-01" }));
  });

  it("409 REPLACEMENT_IN_PROGRESS hiện nguyên văn câu của server (BR-09)", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbApi.uploadDocument).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      detail: { error: "REPLACEMENT_IN_PROGRESS", message_vi: "Văn bản cũ đang có một bản thay thế khác." },
    })));
    renderForm();
    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    await act(async () => {
      submit();
    });

    expect(await screen.findByText("Văn bản cũ đang có một bản thay thế khác.")).toBeTruthy();
  });

  it("gửi đủ scope_ids + audience mặc định “tất cả”, rồi poll job tới ready", async () => {
    vi.mocked(kbApi.uploadDocument).mockResolvedValue({
      document_id: null, job_id: "job_1", status: "processing",
    });
    const { onIngested } = renderForm();

    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    fireEvent.change(screen.getByLabelText("Mã văn bản"), { target: { value: "QĐ-2026-015" } });
    await act(async () => {
      submit();
    });

    expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({
      scope_ids: [13], doc_code: "QĐ-2026-015", audience: [{ kind: "all" }],
    }));
    // Job kết thúc ⇒ danh sách được refresh một lần.
    expect(await screen.findByText("Đã xử lý xong — văn bản sẵn dùng.")).toBeTruthy();
    expect(onIngested).toHaveBeenCalled();
  });

  it("chuyển quyền xem sang nhóm/vai trò thì gửi đúng audience", async () => {
    vi.mocked(kbApi.uploadDocument).mockResolvedValue({
      document_id: null, job_id: "job_1", status: "processing",
    });
    renderForm();

    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    fireEvent.click(screen.getByLabelText("Giới hạn theo nhóm / vai trò"));
    fireEvent.change(screen.getByLabelText("Tên nhóm / vai trò 1"), { target: { value: "finance.tax_lead" } });
    await act(async () => {
      submit();
    });

    expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({
      audience: [{ kind: "group", value: "finance.tax_lead" }],
    }));
  });

  // TD-0281: the picker's accept list is the FE half of the upload contract —
  // it must match services/api/_kb_upload.allowed_extensions() (which now derives
  // .pptx from the shared format registry) and must NOT offer the legacy binary
  // Office formats, which the API refuses with a 422.
  it("nhận .pptx và không mời định dạng Office cũ", async () => {
    renderForm();
    const input = screen.getByLabelText("Tệp văn bản") as HTMLInputElement;
    const accepted = input.accept.split(",").map((s) => s.trim());

    expect(accepted).toEqual([".pdf", ".docx", ".xlsx", ".pptx", ".html", ".md", ".txt"]);
    expect(accepted).not.toContain(".doc");
    expect(accepted).not.toContain(".ppt");
    expect(accepted).not.toContain(".xls");
  });

  it("gửi được tệp .pptx", async () => {
    vi.mocked(kbApi.uploadDocument).mockResolvedValue({
      document_id: null, job_id: "job_1", status: "processing",
    });
    renderForm();

    fireEvent.change(screen.getByLabelText("Tệp văn bản"), {
      target: {
        files: [new File(["x"], "gioi-thieu.pptx", {
          type: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        })],
      },
    });
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    await act(async () => {
      submit();
    });

    expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({
      file: expect.objectContaining({ name: "gioi-thieu.pptx" }),
    }));
  });

  // R-7 (#13): ô nhập ID bị thay bằng ô TÌM theo mã hiệu/tên — không ai nhớ ID, và
  // gõ sai một chữ số thì một văn bản khác bị cho nghỉ.
  it("không còn ô nhập ID văn bản thay thế, chỉ còn ô tìm (R-7)", () => {
    renderForm();

    expect(screen.queryByLabelText("Thay thế văn bản (ID)")).toBeNull();
    const picker = screen.getByLabelText("Văn bản thay thế");
    expect(picker.getAttribute("role")).toBe("combobox");
  });

  // R-12: `category_id` được KIỂM ở bước upload nhưng chỉ GHI được sau khi job tạo
  // dòng kb_document ⇒ màn phải PATCH lại, nếu không danh mục bị drop lặng lẽ.
  it("gán danh mục theo 2 bước: gửi kèm upload rồi PATCH khi job có document_id (R-12)", async () => {
    vi.mocked(kbApi.uploadDocument).mockResolvedValue({
      document_id: null, job_id: "job_1", status: "processing", category_id: 1,
    });
    vi.mocked(kbApi.patchDocument).mockResolvedValue({
      id: 41, doc_code: null, title: "Quy định", status: "ready",
      effective_from: null, effective_to: null, object_key: null, mime_type: null,
      error_code: null, owner_contact: null, supersedes_id: null, version: 1,
      created_at: null, updated_at: null, collection_name: "policy",
      audience: [{ kind: "all" }], scopes: [], chunk_count: 0,
      retracted_faq_ids: [], retract_reason: null,
    });
    renderForm();

    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    fireEvent.change(screen.getByLabelText("Danh mục nghiệp vụ"), { target: { value: "1" } });
    await act(async () => {
      submit();
    });

    // Bước 1: đi kèm form để backend kiểm ngay (sai ⇒ 422 trước khi xử lý tệp).
    expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({ category_id: "1" }));
    // Bước 2: job trả document_id=41 ⇒ PATCH ghi danh mục thật.
    await waitFor(() => expect(kbApi.patchDocument).toHaveBeenCalledWith(41, { category_id: 1 }));
  });

  it("không chọn danh mục ⇒ KHÔNG PATCH gì sau khi job xong", async () => {
    vi.mocked(kbApi.uploadDocument).mockResolvedValue({
      document_id: null, job_id: "job_1", status: "processing",
    });
    renderForm();

    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    await act(async () => {
      submit();
    });

    expect(await screen.findByText("Đã xử lý xong — văn bản sẵn dùng.")).toBeTruthy();
    expect(kbApi.patchDocument).not.toHaveBeenCalled();
  });
});

// R-17 (#1): chính sách nằm trên QMS ⇒ văn bản có thể là một LIÊN KẾT. Hai nhánh
// phải TRUNG THỰC — lấy được nội dung thì nạp như tệp, không lấy được thì nói thẳng
// là chưa có nội dung và không dùng làm căn cứ. Không có nhánh thứ ba.
describe("R-17 — thêm văn bản bằng liên kết QMS", () => {
  const URL = "https://qms.example.com/van-ban/QD-2026-015.pdf";

  function linkResult(over: Partial<KbDocumentLinkResult> = {}): KbDocumentLinkResult {
    return {
      mode: "ingest", document_id: null, job_id: "job_7", status: "processing",
      external_url: URL, reason: null, reason_text: null, document: null, ...over,
    };
  }

  /** Chọn nguồn "liên kết" + dán URL + chọn phạm vi (ràng buộc chung của biểu mẫu). */
  function fillLink(url = URL) {
    fireEvent.click(screen.getByLabelText(/Liên kết QMS/));
    fireEvent.change(screen.getByLabelText("Liên kết văn bản"), { target: { value: url } });
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
  }

  const submitLink = () =>
    fireEvent.click(screen.getByRole("button", { name: "Thêm bằng liên kết" }));

  it("nhánh (a) lấy được nội dung ⇒ gửi mode=auto rồi poll job như tệp tải lên", async () => {
    vi.mocked(kbApi.createDocumentFromLink).mockResolvedValue(linkResult());
    const { onIngested } = renderForm();

    fillLink();
    await act(async () => {
      submitLink();
    });

    expect(kbApi.createDocumentFromLink).toHaveBeenCalledWith(expect.objectContaining({
      url: URL, mode: "auto", scope_ids: [13], audience: [{ kind: "all" }],
    }));
    expect(await screen.findByText(/Đã lấy được nội dung từ liên kết/)).toBeTruthy();
    // Cùng một hợp đồng job với upload ⇒ cùng một câu kết thúc.
    expect(await screen.findByText("Đã xử lý xong — văn bản sẵn dùng.")).toBeTruthy();
    expect(onIngested).toHaveBeenCalled();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("nhánh (b) không lấy được ⇒ nói rõ chưa có nội dung, lý do NGUYÊN VĂN của backend + việc cần làm", async () => {
    vi.mocked(kbApi.createDocumentFromLink).mockResolvedValue(linkResult({
      mode: "link_only", document_id: 41, job_id: null, status: "link_only",
      reason: "link_fetch_auth_required",
      reason_text: "liên kết yêu cầu đăng nhập — chỉ lưu liên kết",
    }));
    const { onIngested } = renderForm();

    fillLink();
    await act(async () => {
      submitLink();
    });

    expect(await screen.findByText("Chỉ có liên kết")).toBeTruthy();
    // Câu của backend, không ghép lại ở FE.
    expect(screen.getByText("liên kết yêu cầu đăng nhập — chỉ lưu liên kết")).toBeTruthy();
    expect(screen.getByText(/chưa có nội dung/)).toBeTruthy();
    expect(screen.getByText(/Cần làm: Tải tệp lên trực tiếp/)).toBeTruthy();
    // Dòng văn bản (kèm danh mục) đã ghi xong ⇒ refresh ngay, KHÔNG poll job, KHÔNG PATCH.
    expect(onIngested).toHaveBeenCalled();
    expect(kbApi.getJob).not.toHaveBeenCalled();
    expect(kbApi.patchDocument).not.toHaveBeenCalled();
  });

  it("chọn “chỉ lưu liên kết” ⇒ gửi mode=link_only (không fetch gì)", async () => {
    vi.mocked(kbApi.createDocumentFromLink).mockResolvedValue(linkResult({
      mode: "link_only", document_id: 42, job_id: null, status: "link_only",
      reason: "link_only_requested",
      reason_text: "chỉ lưu liên kết theo yêu cầu — chưa có nội dung để trả lời",
    }));
    renderForm();

    fillLink();
    fireEvent.click(screen.getByLabelText(/Chỉ lưu liên kết, không lấy nội dung/));
    await act(async () => {
      submitLink();
    });

    expect(kbApi.createDocumentFromLink).toHaveBeenCalledWith(expect.objectContaining({
      mode: "link_only",
    }));
  });

  it("403 của cổng quyền (problem PERMISSION_DENIED + permission) ⇒ câu 'chưa có quyền' chung", async () => {
    const { ApiError, NO_PERMISSION_MESSAGE } = await import("@/lib/http");
    vi.mocked(kbApi.uploadDocument).mockRejectedValue(new ApiError(403, "Forbidden", JSON.stringify({
      code: "PERMISSION_DENIED", permission: "kb.admin", status: 403,
      detail: "Tài khoản chưa có quyền 'kb.admin' để dùng chức năng này.",
    })));
    renderForm();

    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    await act(async () => {
      submit();
    });

    expect(await screen.findByText(NO_PERMISSION_MESSAGE)).toBeTruthy();
  });

  it("chặn ở FE khi liên kết không phải http(s)", async () => {
    renderForm();
    fillLink("qms.example.com/van-ban");
    submitLink();

    expect(await screen.findByText("Dán liên kết văn bản, bắt đầu bằng http:// hoặc https://")).toBeTruthy();
    expect(kbApi.createDocumentFromLink).not.toHaveBeenCalled();
  });

  it("địa chỉ nội bộ bị chặn (422 LINK_ADDRESS_BLOCKED) hiện nguyên văn câu backend", async () => {
    const { ApiError } = await import("@/lib/http");
    // Shape thật của 422 trong routes_kb_doc_link.create_from_link.
    vi.mocked(kbApi.createDocumentFromLink).mockRejectedValue(
      new ApiError(422, "Unprocessable Entity", JSON.stringify({
        detail: {
          error: "LINK_ADDRESS_BLOCKED",
          detail: "Liên kết trỏ tới địa chỉ nội bộ — bị chặn. Nếu đây là hệ thống nội bộ "
            + "hợp lệ, nhờ vận hành thêm host vào danh sách tin cậy.",
        },
      })),
    );
    renderForm();

    fillLink("https://10.0.0.5/van-ban.pdf");
    await act(async () => {
      submitLink();
    });

    expect(await screen.findByText(/bị chặn/)).toBeTruthy();
    // Không có văn bản nào được tạo ⇒ màn không được hiện trạng thái "chỉ có liên kết".
    expect(screen.queryByText("Chỉ có liên kết")).toBeNull();
  });

  it("ẩn ô “Văn bản thay thế” khi nguồn là liên kết (endpoint không nhận supersedes_id)", () => {
    renderForm();

    expect(screen.getByLabelText("Văn bản thay thế")).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/Liên kết QMS/));
    // Gửi rồi bị bỏ im lặng còn tệ hơn không cho chọn.
    expect(screen.queryByLabelText("Văn bản thay thế")).toBeNull();
  });
});

/**
 * R-8 · R-12 (TD-0402) — văn bản bị GIỮ thì màn nạp KHÔNG được nói "nạp xong".
 *
 * `GET /kb/jobs/{id}` trả `document_status`/`document_error_code` của chính văn
 * bản (`_kb_jobs_db._reported`); job `failed` giờ mang CẢ bản sụp lẫn bản bị giữ,
 * nên chỉ hai trường kia phân biệt được. Gỡ `heldStatus` khỏi
 * `DocumentIngestOutcome` ⇒ hai test dưới đỏ: một vì "Đã xử lý xong" hiện lại cho
 * văn bản không dùng được, một vì màn dán nhãn "Xử lý thất bại" cho một lần nạp
 * không hề sụp.
 */
describe("R-8 · R-12 — văn bản bị GIỮ không bao giờ báo “nạp xong”", () => {
  /** Nạp một tệp rồi để job trả về kết cục `job` (mô phỏng một vòng poll). */
  async function uploadWithJobOutcome(job: Partial<KbIngestJob>) {
    vi.mocked(kbApi.uploadDocument).mockResolvedValue({
      document_id: null, job_id: "job_1", status: "processing",
    });
    vi.mocked(kbApi.getJob).mockResolvedValue({
      job_id: "job_1", document_id: 41, status: "failed", error_code: null,
      filename: "qd.pdf", title: "Quy định", created_at: null, ...job,
    });
    renderForm();
    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    await act(async () => {
      submit();
    });
  }

  it("`incomplete` ⇒ nhãn “Chưa đầy đủ” + vì sao/cần làm gì, KHÔNG “Đã xử lý xong”", async () => {
    await uploadWithJobOutcome({
      document_status: "incomplete", document_error_code: "incomplete_broken_text",
    });

    expect(await screen.findByText("Chưa đầy đủ")).toBeTruthy();
    // Câu "vì sao" là bản dịch của ĐÚNG mã lỗi backend gửi (kbLabels.DOC_HOLD_REASON).
    expect(screen.getByText(/Chữ trích ra từ tệp bị vỡ quá nhiều/)).toBeTruthy();
    expect(screen.getByText(/^Cần làm:/)).toBeTruthy();
    expect(screen.queryByText("Đã xử lý xong — văn bản sẵn dùng.")).toBeNull();
    // Ingest KHÔNG sụp ⇒ không dán nhãn thất bại.
    expect(screen.queryByText(/Xử lý thất bại/)).toBeNull();
  });

  it("job `ready` nhưng văn bản bị giữ (dòng cũ) ⇒ vẫn KHÔNG nói “sẵn dùng”", async () => {
    await uploadWithJobOutcome({
      status: "ready", document_status: "incomplete",
      document_error_code: "incomplete_attachment_missing",
    });

    expect(await screen.findByText("Chưa đầy đủ")).toBeTruthy();
    expect(screen.queryByText("Đã xử lý xong — văn bản sẵn dùng.")).toBeNull();
  });

  it("ingest sụp thật (không có `document_status`) ⇒ giữ nguyên câu “Xử lý thất bại”", async () => {
    await uploadWithJobOutcome({ error_code: "broken_text", document_status: null });

    expect(await screen.findByText(/Xử lý thất bại \(broken_text\)/)).toBeTruthy();
    expect(screen.queryByText("Chưa đầy đủ")).toBeNull();
  });
});

// R-30 (ADR-0073): AI chỉ ĐỀ XUẤT danh mục, người chốt — 0 auto-apply (HITL).
// Nhãn LLM không bao giờ tự vào `category_id`; người phải bấm "Dùng đề xuất".
describe("R-30 — đề xuất danh mục bằng AI (HITL)", () => {
  it("nút gợi ý tắt khi chưa có tiêu đề, bật khi có", async () => {
    renderForm();
    const btn = screen.getByRole("button", { name: /Gợi ý danh mục/ });
    expect((btn as HTMLButtonElement).disabled).toBe(true);

    fireEvent.change(screen.getByLabelText("Tiêu đề"), { target: { value: "Quy định công tác phí" } });
    expect((btn as HTMLButtonElement).disabled).toBe(false);
  });

  it("đề xuất hiện nhãn + lý do, CHỈ áp khi người bấm — không tự ghi", async () => {
    vi.mocked(kbApi.suggestCategory).mockResolvedValue({
      suggestion: { slug: "human-resources", reason: "Văn bản về chế độ nhân sự.", model: "gemma-4-26B" },
    });
    renderForm();

    fireEvent.change(screen.getByLabelText("Tiêu đề"), { target: { value: "Chế độ phép năm" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Gợi ý danh mục/ }));
    });

    // Gửi đúng chữ của văn bản (title), không có document_id lúc upload.
    expect(kbApi.suggestCategory).toHaveBeenCalledWith({ title: "Chế độ phép năm" });
    // "Nhân sự" cũng là một <option>; khẳng định qua lý do (duy nhất) + nút áp.
    expect(await screen.findByText("Văn bản về chế độ nhân sự.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Dùng đề xuất" })).toBeTruthy();

    const select = screen.getByLabelText("Danh mục nghiệp vụ") as HTMLSelectElement;
    // CHƯA áp: ô danh mục vẫn "Chưa phân loại" dù đã có đề xuất.
    expect(select.value).toBe("");

    fireEvent.click(screen.getByRole("button", { name: "Dùng đề xuất" }));
    expect(select.value).toBe("1");
  });

  it("không có đề xuất ⇒ nói rõ, không chặn gì (fail-closed)", async () => {
    vi.mocked(kbApi.suggestCategory).mockResolvedValue({ suggestion: null });
    renderForm();

    fireEvent.change(screen.getByLabelText("Tiêu đề"), { target: { value: "Văn bản lạ" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Gợi ý danh mục/ }));
    });

    expect(await screen.findByText(/Chưa có đề xuất phù hợp/)).toBeTruthy();
    const select = screen.getByLabelText("Danh mục nghiệp vụ") as HTMLSelectElement;
    expect(select.value).toBe("");
  });

  it("bỏ đề xuất ⇒ gỡ thẻ đề xuất, ô danh mục giữ nguyên", async () => {
    vi.mocked(kbApi.suggestCategory).mockResolvedValue({
      suggestion: { slug: "human-resources", reason: "lý do", model: "m" },
    });
    renderForm();

    fireEvent.change(screen.getByLabelText("Tiêu đề"), { target: { value: "x" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Gợi ý danh mục/ }));
    });
    expect(await screen.findByText("lý do")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Bỏ đề xuất" }));
    expect(screen.queryByRole("button", { name: "Dùng đề xuất" })).toBeNull();
  });
});
