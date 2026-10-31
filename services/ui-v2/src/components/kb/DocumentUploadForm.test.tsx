import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DocumentUploadForm } from "@/components/kb/DocumentUploadForm";
import { kbApi } from "@/lib/kbApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { ApiError, NO_PERMISSION_MESSAGE } from "@/lib/http";
import type { KbIngestJob, KbScope } from "@/lib/kbTypes";
import type { KbCategory, KbDocumentDuplicateWarning, KbDocumentLinkResult } from "@/lib/kbDocTypes";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    uploadDocument: vi.fn(), getJob: vi.fn(),
    // R-7 (ô tìm văn bản thay thế) + R-12 (gán danh mục ở bước 2).
    listDocuments: vi.fn(), patchDocument: vi.fn(),
    // R-17 / v2 R-33 — tạo văn bản bằng liên kết QMS (đọc một lần).
    createDocumentFromLink: vi.fn(),
    // R-30 — đề xuất danh mục bằng AI (HITL, 0 auto-apply).
    suggestCategory: vi.fn(),
  },
}));
vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return { ...actual, kbLifecycleApi: { ...actual.kbLifecycleApi, duplicateCheck: vi.fn() } };
});
// SHA-256 thật cần Web Crypto + File.arrayBuffer; ở đây chỉ cần biết giá trị đi vào kiểm trùng.
vi.mock("@/lib/kbDocLabels", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbDocLabels")>();
  return { ...actual, sha256Hex: vi.fn(async () => "a".repeat(64)) };
});

const SCOPES: KbScope[] = [
  { id: 12, shared: false, business_unit: "pharmacy", label: "Long Châu · Nhà thuốc",
    aliases: [], source_department_codes: [], status: "active" },
  { id: 13, shared: false, business_unit: "vaccine", label: "Long Châu · Vaccine",
    aliases: [], source_department_codes: [], status: "active" },
];

const CATEGORIES: KbCategory[] = [
  { id: 1, shared: true, slug: "human-resources", label: "Nhân sự", ord: 10, status: "active" },
];

const DUP: KbDocumentDuplicateWarning = {
  document_id: 31, display_code: "VB-2026-00031", title: "Quy định nghỉ phép cũ", doc_code: "QĐ-2026-015",
  lifecycle_status: "effective", match: ["same_code"], suggest_replacement: true,
  message_vi: "Trùng số hiệu với VB-2026-00031 — văn bản thay thế?",
};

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

function pickFile(name = "qd.pdf", type = "application/pdf") {
  fireEvent.change(screen.getByLabelText("Tệp văn bản"), { target: { files: [new File(["x"], name, { type })] } });
}

/** Mọi trường bắt buộc v2 (R-28): mã, ngày hiệu lực, danh mục, phạm vi (+ tệp). */
function fillRequired({ file = true, code = "QĐ-2026-015", from = "2026-01-01" } = {}) {
  if (file) pickFile();
  fireEvent.change(screen.getByLabelText(/^Mã văn bản/), { target: { value: code } });
  fireEvent.change(screen.getByLabelText(/^Hiệu lực từ/), { target: { value: from } });
  fireEvent.change(screen.getByLabelText(/^Danh mục nghiệp vụ/), { target: { value: "1" } });
  fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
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
  vi.mocked(kbApi.uploadDocument).mockResolvedValue({ document_id: null, job_id: "job_1", status: "processing" });
  vi.mocked(kbApi.patchDocument).mockResolvedValue({} as never);
  vi.mocked(kbLifecycleApi.duplicateCheck).mockResolvedValue({ department: "hr", duplicates: [], count: 0 });
});

describe("v2 R-28 — trường bắt buộc", () => {
  it.each([
    ["mã văn bản", { code: "" }, "Nhập mã văn bản."],
    ["ngày hiệu lực", { from: "" }, "Ngày hiệu lực bắt buộc."],
  ])("thiếu %s ⇒ chặn ở FE, không kiểm trùng, không tải", async (_n, over, msg) => {
    renderForm();
    fillRequired(over);
    submit();
    expect(await screen.findByText(msg)).toBeTruthy();
    expect(kbLifecycleApi.duplicateCheck).not.toHaveBeenCalled();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("thiếu danh mục ⇒ chặn", async () => {
    renderForm();
    fillRequired();
    fireEvent.change(screen.getByLabelText(/^Danh mục nghiệp vụ/), { target: { value: "" } });
    submit();
    expect(await screen.findByText("Chọn danh mục nghiệp vụ.")).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("chặn gửi khi chưa chọn phạm vi áp dụng", async () => {
    renderForm();
    fillRequired();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    submit();
    expect(await screen.findByText("Chọn ít nhất một phạm vi áp dụng.")).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("chặn gửi khi chưa chọn tệp", async () => {
    renderForm();
    fillRequired({ file: false });
    submit();
    expect(await screen.findByText(/Chọn tệp văn bản/)).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("422 DOC_CODE_REQUIRED của server hiện nguyên câu", async () => {
    vi.mocked(kbApi.uploadDocument).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: { error: "DOC_CODE_REQUIRED", message_vi: "Mã văn bản là bắt buộc." },
    })));
    renderForm();
    fillRequired();
    submit();
    expect(await screen.findByText("Mã văn bản là bắt buộc.")).toBeTruthy();
  });
});

describe("Quản trị kho văn bản — biểu mẫu tải lên", () => {
  it("chặn gửi khi ngày hết hiệu lực không sau ngày hiệu lực (BR-07)", async () => {
    renderForm();
    fillRequired({ from: "2999-03-01" });
    fireEvent.change(screen.getByLabelText("Hết hiệu lực"), { target: { value: "2999-03-01" } });
    submit();
    expect(await screen.findByText("Ngày hết hiệu lực phải sau ngày hiệu lực.")).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("chặn gửi khi ngày hết hiệu lực ≤ hôm nay (BR-07)", async () => {
    renderForm();
    fillRequired();
    fireEvent.change(screen.getByLabelText("Hết hiệu lực"), { target: { value: "2020-01-01" } });
    submit();
    expect(await screen.findByText("Ngày hết hiệu lực phải sau hôm nay.")).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("nhận ngày hiệu lực ở quá khứ (BR-07)", async () => {
    renderForm();
    fillRequired({ from: "2020-01-01" });
    submit();
    await waitFor(() => expect(kbApi.uploadDocument).toHaveBeenCalledWith(
      expect.objectContaining({ effective_from: "2020-01-01" })));
  });

  it("409 REPLACEMENT_IN_PROGRESS hiện nguyên văn câu của server (BR-09)", async () => {
    vi.mocked(kbApi.uploadDocument).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      detail: { error: "REPLACEMENT_IN_PROGRESS", message_vi: "Văn bản cũ đang có một bản thay thế khác." },
    })));
    renderForm();
    fillRequired();
    submit();
    expect(await screen.findByText("Văn bản cũ đang có một bản thay thế khác.")).toBeTruthy();
  });

  it("gửi đủ trường + audience mặc định “tất cả”, rồi poll job tới ready", async () => {
    const { onIngested } = renderForm();
    fillRequired();
    submit();
    await waitFor(() => expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({
      scope_ids: [13], doc_code: "QĐ-2026-015", effective_from: "2026-01-01", category_id: "1",
      audience: [{ kind: "all" }],
    })));
    expect(await screen.findByText("Đã xử lý xong — văn bản sẵn dùng.")).toBeTruthy();
    expect(onIngested).toHaveBeenCalled();
  });

  it("chuyển quyền xem sang nhóm/vai trò thì gửi đúng audience", async () => {
    renderForm();
    fillRequired();
    fireEvent.click(screen.getByLabelText("Giới hạn theo nhóm / vai trò"));
    fireEvent.change(screen.getByLabelText("Tên nhóm / vai trò 1"), { target: { value: "finance.tax_lead" } });
    submit();
    await waitFor(() => expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({
      audience: [{ kind: "group", value: "finance.tax_lead" }],
    })));
  });

  // TD-0281: accept list = nửa FE của hợp đồng upload; không mời định dạng Office cũ.
  it("nhận .pptx và không mời định dạng Office cũ", () => {
    renderForm();
    const input = screen.getByLabelText("Tệp văn bản") as HTMLInputElement;
    const accepted = input.accept.split(",").map((s) => s.trim());
    expect(accepted).toEqual([".pdf", ".docx", ".xlsx", ".pptx", ".html", ".md", ".txt"]);
    expect(accepted).not.toContain(".doc");
  });

  it("gửi được tệp .pptx", async () => {
    renderForm();
    fillRequired({ file: false });
    pickFile("gioi-thieu.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation");
    submit();
    await waitFor(() => expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({
      file: expect.objectContaining({ name: "gioi-thieu.pptx" }),
    })));
  });

  it("không còn ô nhập ID văn bản thay thế, chỉ còn ô tìm (R-7)", () => {
    renderForm();
    expect(screen.queryByLabelText("Thay thế văn bản (ID)")).toBeNull();
    expect(screen.getByLabelText("Thay cho văn bản").getAttribute("role")).toBe("combobox");
  });

  // S11 F-3: server ghi danh mục lên job và đặt vào dòng lúc tạo ⇒ không còn PATCH bước 2.
  it("danh mục đi kèm upload, không PATCH lại khi job xong (F-3)", async () => {
    renderForm();
    fillRequired();
    submit();
    await waitFor(() => expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({ category_id: "1" })));
    await waitFor(() => expect(kbApi.getJob).toHaveBeenCalled());
    expect(kbApi.patchDocument).not.toHaveBeenCalled();
  });

  it("403 của cổng quyền (problem PERMISSION_DENIED + permission) ⇒ câu 'chưa có quyền' chung", async () => {
    vi.mocked(kbApi.uploadDocument).mockRejectedValue(new ApiError(403, "Forbidden", JSON.stringify({
      code: "PERMISSION_DENIED", permission: "kb.admin", status: 403,
      detail: "Tài khoản chưa có quyền 'kb.admin' để dùng chức năng này.",
    })));
    renderForm();
    fillRequired();
    submit();
    expect(await screen.findByText(NO_PERMISSION_MESSAGE)).toBeTruthy();
  });
});

// v2 R-31 / R-49: kiểm trùng TRƯỚC khi gửi tệp (SHA-256 tính ở trình duyệt).
describe("v2 R-49 — kiểm trùng trước khi tải lên", () => {
  it("gửi danh mục + mã + SHA-256 của tệp tới duplicate-check trước khi upload", async () => {
    renderForm();
    fillRequired();
    submit();
    await waitFor(() => expect(kbApi.uploadDocument).toHaveBeenCalled());
    expect(kbLifecycleApi.duplicateCheck).toHaveBeenCalledWith({
      category_id: 1, doc_code: "QĐ-2026-015", sha256: "a".repeat(64),
    });
    const checkOrder = vi.mocked(kbLifecycleApi.duplicateCheck).mock.invocationCallOrder[0];
    expect(checkOrder).toBeLessThan(vi.mocked(kbApi.uploadDocument).mock.invocationCallOrder[0]);
  });

  it("có trùng ⇒ KHÔNG tải, hiện cảnh báo; tick “Vẫn tải lên” rồi bấm lại ⇒ tải", async () => {
    vi.mocked(kbLifecycleApi.duplicateCheck).mockResolvedValue({ department: "hr", duplicates: [DUP], count: 1 });
    renderForm();
    fillRequired();
    submit();
    expect(await screen.findByText(DUP.message_vi)).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();

    fireEvent.click(screen.getByLabelText("Vẫn tải lên như văn bản mới"));
    submit();
    await waitFor(() => expect(kbApi.uploadDocument).toHaveBeenCalledTimes(1));
    expect(vi.mocked(kbApi.uploadDocument).mock.calls[0][0].supersedes_id).toBe("");
  });

  it("“Chọn … làm văn bản thay thế” ⇒ gửi supersedes_id; trùng với chính văn bản đó không chặn", async () => {
    vi.mocked(kbLifecycleApi.duplicateCheck).mockResolvedValue({ department: "hr", duplicates: [DUP], count: 1 });
    renderForm();
    fillRequired();
    submit();
    fireEvent.click(await screen.findByRole("button", { name: "Chọn VB-2026-00031 làm văn bản cũ (bị thay)" }));
    expect(screen.getByText("VB-2026-00031 · Quy định nghỉ phép cũ")).toBeTruthy();
    submit();
    await waitFor(() => expect(kbApi.uploadDocument).toHaveBeenCalledWith(
      expect.objectContaining({ supersedes_id: "31" })));
  });

  it("kiểm trùng lỗi ⇒ nói rõ, KHÔNG tải (fail-loud)", async () => {
    vi.mocked(kbLifecycleApi.duplicateCheck).mockRejectedValue(new Error("boom"));
    renderForm();
    fillRequired();
    submit();
    expect(await screen.findByText(/Không kiểm trùng được/)).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("đổi mã văn bản ⇒ bỏ kết quả kiểm cũ (lựa chọn “vẫn tải” không còn áp)", async () => {
    vi.mocked(kbLifecycleApi.duplicateCheck).mockResolvedValue({ department: "hr", duplicates: [DUP], count: 1 });
    renderForm();
    fillRequired();
    submit();
    expect(await screen.findByText(DUP.message_vi)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/^Mã văn bản/), { target: { value: "QĐ-2026-099" } });
    expect(screen.queryByText(DUP.message_vi)).toBeNull();
  });
});

// v2 R-33 / OQ-12: liên kết QMS đọc MỘT lần; không đọc được ⇒ từ chối, không có "chỉ lưu liên kết".
describe("v2 R-33 — thêm văn bản bằng liên kết QMS", () => {
  const URL = "https://qms.example.com/van-ban/QD-2026-015.pdf";

  function linkResult(over: Partial<KbDocumentLinkResult> = {}): KbDocumentLinkResult {
    return {
      mode: "ingest", document_id: null, job_id: "job_7", status: "processing",
      external_url: URL, reason: null, reason_text: null, document: null, ...over,
    };
  }

  function fillLink(url = URL) {
    fireEvent.click(screen.getByLabelText(/Liên kết QMS/));
    fireEvent.change(screen.getByLabelText("Liên kết văn bản"), { target: { value: url } });
    fillRequired({ file: false });
  }

  const submitLink = () => fireEvent.click(screen.getByRole("button", { name: "Thêm bằng liên kết" }));

  it("ghi chú QMS: đọc một lần, không tự đồng bộ; không còn lựa chọn “chỉ lưu liên kết”", () => {
    renderForm();
    expect(screen.getAllByText(/đọc nội dung một lần lúc tải lên, không tự đồng bộ/).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByLabelText(/Liên kết QMS/));
    expect(screen.queryByLabelText(/Chỉ lưu liên kết/)).toBeNull();
  });

  it("đọc được ⇒ gửi mode=auto + trường bắt buộc, rồi poll job như tệp tải lên", async () => {
    vi.mocked(kbApi.createDocumentFromLink).mockResolvedValue(linkResult());
    const { onIngested } = renderForm();
    fillLink();
    submitLink();
    await waitFor(() => expect(kbApi.createDocumentFromLink).toHaveBeenCalledWith(expect.objectContaining({
      url: URL, mode: "auto", scope_ids: [13], doc_code: "QĐ-2026-015", effective_from: "2026-01-01", category_id: 1,
    })));
    // Đường link không có tệp ⇒ kiểm trùng theo mã, không có SHA-256.
    expect(kbLifecycleApi.duplicateCheck).toHaveBeenCalledWith({ category_id: 1, doc_code: "QĐ-2026-015", sha256: null });
    expect(await screen.findByText(/Đã lấy được nội dung từ liên kết/)).toBeTruthy();
    expect(await screen.findByText("Đã xử lý xong — văn bản sẵn dùng.")).toBeTruthy();
    expect(onIngested).toHaveBeenCalled();
  });

  it("422 QMS_UNREADABLE ⇒ hiện câu + lý do của server, không có văn bản nào được tạo", async () => {
    vi.mocked(kbApi.createDocumentFromLink).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: {
        error: "QMS_UNREADABLE", reason: "link_fetch_auth_required",
        reason_text: "liên kết yêu cầu đăng nhập",
        message_vi: "Không đọc được nội dung liên kết QMS — tải tệp lên thay thế.",
      },
    })));
    const { onIngested } = renderForm();
    fillLink();
    submitLink();
    expect(await screen.findByText(
      "Không đọc được nội dung liên kết QMS — tải tệp lên thay thế. — liên kết yêu cầu đăng nhập")).toBeTruthy();
    expect(onIngested).not.toHaveBeenCalled();
    expect(kbApi.getJob).not.toHaveBeenCalled();
  });

  it("chặn ở FE khi liên kết không phải http(s)", async () => {
    renderForm();
    fillLink("qms.example.com/van-ban");
    submitLink();
    expect(await screen.findByText("Dán liên kết văn bản, bắt đầu bằng http:// hoặc https://")).toBeTruthy();
    expect(kbApi.createDocumentFromLink).not.toHaveBeenCalled();
  });

  it("địa chỉ nội bộ bị chặn (422 LINK_ADDRESS_BLOCKED) hiện nguyên văn câu backend", async () => {
    vi.mocked(kbApi.createDocumentFromLink).mockRejectedValue(new ApiError(422, "Unprocessable Entity", JSON.stringify({
      detail: { error: "LINK_ADDRESS_BLOCKED", detail: "Liên kết trỏ tới địa chỉ nội bộ — bị chặn." },
    })));
    renderForm();
    fillLink("https://10.0.0.5/van-ban.pdf");
    submitLink();
    expect(await screen.findByText(/bị chặn/)).toBeTruthy();
  });

  it("ẩn ô “Văn bản thay thế” khi nguồn là liên kết (endpoint không nhận supersedes_id)", () => {
    renderForm();
    expect(screen.getByLabelText("Thay cho văn bản")).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/Liên kết QMS/));
    expect(screen.queryByLabelText("Thay cho văn bản")).toBeNull();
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
    fillRequired();
    submit();
    await waitFor(() => expect(kbApi.uploadDocument).toHaveBeenCalled());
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

    const select = screen.getByLabelText(/^Danh mục nghiệp vụ/) as HTMLSelectElement;
    // CHƯA áp: ô danh mục vẫn trống dù đã có đề xuất.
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
    const select = screen.getByLabelText(/^Danh mục nghiệp vụ/) as HTMLSelectElement;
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
