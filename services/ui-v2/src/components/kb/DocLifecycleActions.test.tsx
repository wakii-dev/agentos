import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { DocumentLifecycleActions } from "@/components/kb/DocLifecycleActions";
import { DocContentReview } from "@/components/kb/DocContentReview";
import { kbApi } from "@/lib/kbApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { ApiError } from "@/lib/http";
import type { KbLifecycleDocumentDetail } from "@/lib/kbDocTypes";

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return {
    ...actual,
    kbApi: {
      ...actual.kbApi, reviewOcrDocument: vi.fn(), documentDependents: vi.fn(),
      documentContent: vi.fn(), getJob: vi.fn(),
    },
  };
});
vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return {
    ...actual,
    kbLifecycleApi: {
      ...actual.kbLifecycleApi, removeDocument: vi.fn(), editDates: vi.fn(),
      confirmReplacement: vi.fn(), rejectReplacement: vi.fn(), editOcrText: vi.fn(), readOcrText: vi.fn(),
      previewReupload: vi.fn(), confirmReupload: vi.fn(),
    },
  };
});

function lifecycleDoc(over: Partial<KbLifecycleDocumentDetail> = {}): KbLifecycleDocumentDetail {
  return {
    id: 7, doc_code: "QĐ-01", title: "Quy định nghỉ phép", status: "ready",
    effective_from: "2026-01-01", effective_to: null, object_key: null, mime_type: null,
    error_code: null, owner_contact: null, supersedes_id: null, version: 1,
    created_at: null, updated_at: null, collection_name: "policy",
    audience: [{ kind: "all" }], scopes: [], chunk_count: 3,
    lifecycle_status: "effective", serving: true, row_version: 4,
    display_code: "VB-2026-00007", replace_confirmed: null,
    allowed_actions: ["dates", "remove", "reupload", "add_faq"],
    ...over,
  };
}

function renderActions(doc: KbLifecycleDocumentDetail, onChanged = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <DocumentLifecycleActions doc={doc} onChanged={onChanged} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { onChanged };
}

/** v2 R-30: bộ duyệt OCR chỉ nằm ở tab "Nội dung đã trích" (`DocContentReview`). */
function renderOcr(doc: KbLifecycleDocumentDetail, onChanged = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <DocContentReview doc={doc} onChanged={onChanged} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { onChanged };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.documentDependents).mockResolvedValue({
    document_id: 7, faq_published: 2, faq_total: 3, facts: 0,
  });
  vi.mocked(kbApi.documentContent).mockResolvedValue({
    document_id: 7, sections: [{ section_id: 1, section_path: "Điều 1", ord: 1, chunk_count: 1, text: "Nghỉ 12 ngày" }],
    count: 1, limit: 10, offset: 0, total: 1, chunk_total: 1,
  });
});

describe("DocumentLifecycleActions — chỉ hiện khi văn bản theo vòng đời và còn mở", () => {
  it("văn bản trước vòng đời (lifecycle_status null) ⇒ không có nút", () => {
    renderActions(lifecycleDoc({ lifecycle_status: null }));
    expect(screen.queryByRole("button", { name: /Sửa ngày/ })).toBeNull();
  });

  it("trạng thái cuối ⇒ không có nút (không có lối ra)", () => {
    renderActions(lifecycleDoc({ lifecycle_status: "expired" }));
    expect(screen.queryByRole("button", { name: /Gỡ văn bản/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Sửa ngày/ })).toBeNull();
  });

  it("#2778 — “Bị thay thế” + server trao `dates` ⇒ CHỈ nút sửa ngày hết hiệu lực", () => {
    renderActions(lifecycleDoc({ lifecycle_status: "superseded", allowed_actions: ["dates"] }));
    expect(screen.getByRole("button", { name: /^Sửa ngày hết hiệu lực:/ }).textContent).toContain(
      "Sửa ngày hết hiệu lực");
    expect(screen.queryByRole("button", { name: /Gỡ văn bản/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Tải lại tệp/ })).toBeNull();
  });

  it("#2778 — “Bị thay thế” mà server không trao `dates` (Cấp 1) ⇒ không có nút", () => {
    renderActions(lifecycleDoc({ lifecycle_status: "superseded", allowed_actions: [] }));
    expect(screen.queryByRole("button", { name: /Sửa ngày/ })).toBeNull();
  });

  it("nút = allowed_actions của server: Cấp 1 chỉ có `dates` ⇒ chỉ Sửa ngày", () => {
    renderActions(lifecycleDoc({ allowed_actions: ["dates", "add_faq"] }));
    expect(screen.getByRole("button", { name: /^Sửa ngày hiệu lực/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Tải lại tệp/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Gỡ văn bản/ })).toBeNull();
  });

  it("không có allowed_actions (admin chỉ đọc / phòng ban khác) ⇒ không nút", () => {
    renderActions(lifecycleDoc({ allowed_actions: [] }));
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("v2: không có “Ngừng hiệu lực”; + Thêm FAQ khi server trao add_faq", () => {
    const onAddFaq = vi.fn();
    const client = new QueryClient();
    render(
      <QueryClientProvider client={client}><MemoryRouter>
        <DocumentLifecycleActions doc={lifecycleDoc()} onAddFaq={onAddFaq} />
      </MemoryRouter></QueryClientProvider>,
    );
    expect(screen.queryByText(/Ngừng hiệu lực/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Thêm FAQ vào văn bản/ }));
    expect(onAddFaq).toHaveBeenCalled();
  });

  it("Hiệu lực ⇒ Sửa ngày · Tải lại tệp · Gỡ văn bản", () => {
    renderActions(lifecycleDoc());
    expect(screen.getByRole("button", { name: /^Sửa ngày hiệu lực/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Tải lại tệp/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Gỡ văn bản/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Xác nhận văn bản mới .* thay văn bản cũ$/ })).toBeNull();
  });
});

describe("UC5 — gỡ văn bản theo vòng đời", () => {
  it("lý do bắt buộc, gửi row_version, báo số FAQ đã rút từ response", async () => {
    vi.mocked(kbLifecycleApi.removeDocument).mockResolvedValue({
      result: { document_id: 7, from: "effective", to: "removed", retracted_faq: [1, 2], serving: false, journal_id: 9 },
      document: lifecycleDoc({ lifecycle_status: "removed" }),
    });
    const { onChanged } = renderActions(lifecycleDoc());
    fireEvent.click(screen.getByRole("button", { name: /^Gỡ văn bản/ }));

    const submit = await screen.findByRole("button", { name: "Gỡ văn bản" });
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/Lý do gỡ/), { target: { value: "Văn bản ban hành nhầm" } });
    fireEvent.click(submit);

    await waitFor(() => expect(kbLifecycleApi.removeDocument).toHaveBeenCalledWith(7, {
      reason: "Văn bản ban hành nhầm", row_version: 4,
    }));
    expect(await screen.findByText(/rút 2 câu hỏi đáp/)).toBeTruthy();
    expect(onChanged).toHaveBeenCalled();
  });

  it("409 STALE_VERSION ⇒ hiện “Đã được X xử lý” và tải lại hàng", async () => {
    vi.mocked(kbLifecycleApi.removeDocument).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      detail: { error: "STALE_VERSION", message_vi: "Đã được hr.lead xử lý lúc 10:05.", edited_by: "hr.lead" },
    })));
    const { onChanged } = renderActions(lifecycleDoc());
    fireEvent.click(screen.getByRole("button", { name: /^Gỡ văn bản/ }));
    fireEvent.change(await screen.findByLabelText(/Lý do gỡ/), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Gỡ văn bản" }));

    expect(await screen.findByText("Đã được hr.lead xử lý lúc 10:05.")).toBeTruthy();
    expect(onChanged).toHaveBeenCalled();
  });
});

describe("R-30 — thanh thao tác KHÔNG có nút duyệt / từ chối OCR", () => {
  const OCR = lifecycleDoc({
    lifecycle_status: "ocr_review", serving: false, allowed_actions: ["dates", "ocr_approve", "ocr_reject", "ocr_edit"],
  });

  it("chỉ có “Đọc nội dung để duyệt OCR”, bấm ⇒ mở tab Nội dung đã trích", () => {
    const onReadOcr = vi.fn();
    const client = new QueryClient();
    render(
      <QueryClientProvider client={client}><MemoryRouter>
        <DocumentLifecycleActions doc={OCR} onReadOcr={onReadOcr} />
      </MemoryRouter></QueryClientProvider>,
    );
    expect(screen.queryByRole("button", { name: /^Duyệt văn bản OCR/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Từ chối duyệt OCR/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Đọc nội dung để duyệt OCR/ }));
    expect(onReadOcr).toHaveBeenCalled();
  });

  it("đang ở tab nội dung (không truyền onReadOcr) ⇒ không có nút đọc", () => {
    renderActions(OCR);
    expect(screen.queryByRole("button", { name: /Đọc nội dung để duyệt OCR/ })).toBeNull();
  });
});

describe("UC3/UC4 — duyệt OCR ở tab Nội dung đã trích", () => {
  it("bộ duyệt đặt cạnh chữ đã trích", async () => {
    renderOcr(lifecycleDoc({ lifecycle_status: "ocr_review", allowed_actions: ["ocr_approve"] }));
    expect(screen.getByTestId("doc-ocr-review")).toBeTruthy();
    expect(await screen.findByText("Nghỉ 12 ngày")).toBeTruthy();
  });

  it("không có quyền OCR ⇒ chỉ xem chữ, không có bộ duyệt", async () => {
    renderOcr(lifecycleDoc({ lifecycle_status: "ocr_review", allowed_actions: [] }));
    expect(await screen.findByText("Nghỉ 12 ngày")).toBeTruthy();
    expect(screen.queryByTestId("doc-ocr-review")).toBeNull();
  });

  it("Duyệt gửi row_version", async () => {
    vi.mocked(kbApi.reviewOcrDocument).mockResolvedValue({} as never);
    renderOcr(lifecycleDoc({ lifecycle_status: "ocr_review", serving: false, allowed_actions: ["dates", "ocr_approve", "ocr_reject", "ocr_edit"] }));
    expect(screen.queryByRole("button", { name: /^Tải lại tệp/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Duyệt văn bản OCR/ }));
    await waitFor(() => expect(kbApi.reviewOcrDocument).toHaveBeenCalledWith(7, "ready", { row_version: 4 }));
  });

  it("ngày hết hiệu lực ≤ hôm nay ⇒ server không trao ocr_approve ⇒ không nút Duyệt, có lý do (BR-07)", () => {
    renderOcr(lifecycleDoc({
      lifecycle_status: "ocr_review", effective_to: "2020-01-01",
      allowed_actions: ["dates", "ocr_reject", "ocr_edit"],
    }));
    expect(screen.queryByRole("button", { name: /^Duyệt văn bản OCR/ })).toBeNull();
    expect(screen.getByText(/Chưa duyệt được: ngày hết hiệu lực/)).toBeTruthy();
  });

  it("Từ chối OCR hỏi lại (trạng thái cuối) rồi gửi archived + row_version + ghi chú", async () => {
    vi.mocked(kbApi.reviewOcrDocument).mockResolvedValue({} as never);
    renderOcr(lifecycleDoc({ lifecycle_status: "ocr_review", allowed_actions: ["dates", "ocr_approve", "ocr_reject", "ocr_edit"] }));
    fireEvent.click(screen.getByRole("button", { name: /^Từ chối duyệt OCR/ }));
    expect(kbApi.reviewOcrDocument).not.toHaveBeenCalled();
    fireEvent.change(await screen.findByLabelText(/Ghi chú/), { target: { value: "Ảnh mờ" } });
    fireEvent.click(screen.getByRole("button", { name: "Từ chối OCR" }));
    await waitFor(() => expect(kbApi.reviewOcrDocument).toHaveBeenCalledWith(7, "archived", {
      row_version: 4, note: "Ảnh mờ",
    }));
  });

  it("Sửa chữ OCR: nạp chữ OCR GỐC (readOcrText), lưu kèm row_version của lần đọc đó", async () => {
    vi.mocked(kbLifecycleApi.readOcrText).mockResolvedValue({
      document_id: 7, row_version: 6, text: "Điều 1\n\nĐiều 2", chars: 14, redaction_placeholders: 0,
    });
    vi.mocked(kbLifecycleApi.editOcrText).mockResolvedValue({ document: lifecycleDoc(), status: "processing" });
    renderOcr(lifecycleDoc({ lifecycle_status: "ocr_review", allowed_actions: ["dates", "ocr_approve", "ocr_reject", "ocr_edit"] }));
    fireEvent.click(screen.getByRole("button", { name: /^Sửa chữ OCR/ }));
    const box = await screen.findByLabelText("Nội dung (Markdown)");
    await waitFor(() => expect((box as HTMLTextAreaElement).value).toBe("Điều 1\n\nĐiều 2"));
    // Chữ ban đầu là chữ OCR GỐC (readOcrText), không phải chữ đã trích của tab.
    expect(kbLifecycleApi.readOcrText).toHaveBeenCalledWith(7);
    expect(screen.queryByTestId("ocr-redaction-warning")).toBeNull();
    fireEvent.change(box, { target: { value: "Điều 1 đã sửa" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu chữ OCR" }));
    await waitFor(() => expect(kbLifecycleApi.editOcrText).toHaveBeenCalledWith(7, {
      text: "Điều 1 đã sửa", row_version: 6,
    }));
  });

  it("chữ còn ô che ⇒ cảnh báo số ô; server 422 OCR_TEXT_REDACTED ⇒ câu hướng dẫn, hộp vẫn mở", async () => {
    vi.mocked(kbLifecycleApi.readOcrText).mockResolvedValue({
      document_id: 7, row_version: 6, text: "Ông «PERSON_1» nghỉ", chars: 19, redaction_placeholders: 1,
    });
    vi.mocked(kbLifecycleApi.editOcrText).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: { error: "OCR_TEXT_REDACTED", message_vi: "Chữ còn ô che." },
    })));
    renderOcr(lifecycleDoc({ lifecycle_status: "ocr_review", allowed_actions: ["dates", "ocr_approve", "ocr_reject", "ocr_edit"] }));
    fireEvent.click(screen.getByRole("button", { name: /^Sửa chữ OCR/ }));
    expect((await screen.findByTestId("ocr-redaction-warning")).textContent).toMatch(/1 ô che/);
    fireEvent.click(screen.getByRole("button", { name: "Lưu chữ OCR" }));
    expect(await screen.findByText(/thay mọi ô che bằng chữ thật/)).toBeTruthy();
    expect(screen.getByLabelText("Nội dung (Markdown)")).toBeTruthy();
  });

  it("không có ocr_edit ⇒ không có nút Sửa chữ OCR (không đọc chữ gốc)", () => {
    renderOcr(lifecycleDoc({ lifecycle_status: "ocr_review", allowed_actions: ["ocr_approve"] }));
    expect(screen.queryByRole("button", { name: /^Sửa chữ OCR/ })).toBeNull();
    expect(kbLifecycleApi.readOcrText).not.toHaveBeenCalled();
  });
});

describe("UC8 / R-22 — thay thế + trùng", () => {
  it("bản thay thế chưa xác nhận ⇒ có Xác nhận / Từ chối thay thế", () => {
    renderActions(lifecycleDoc({
      supersedes_id: 3, replace_confirmed: false, serving: false,
      allowed_actions: ["dates", "replacement_confirm", "replacement_reject"],
    }));
    expect(screen.getByRole("button", { name: /^Xác nhận văn bản mới .* thay văn bản cũ$/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Từ chối để văn bản mới .* thay văn bản cũ$/ })).toBeTruthy();
  });

  it("bản thay thế đang chờ (chưa sẵn sàng) ⇒ server chỉ trao reject ⇒ không có Xác nhận", () => {
    renderActions(lifecycleDoc({
      supersedes_id: 3, replace_confirmed: false, serving: false, allowed_actions: ["replacement_reject"],
    }));
    expect(screen.queryByRole("button", { name: /^Xác nhận văn bản mới .* thay văn bản cũ$/ })).toBeNull();
    expect(screen.getByRole("button", { name: /^Từ chối để văn bản mới .* thay văn bản cũ$/ })).toBeTruthy();
  });

  it("đã xác nhận nhưng chưa tra cứu ⇒ banner cutover hoãn", () => {
    renderActions(lifecycleDoc({ supersedes_id: 3, replace_confirmed: true, serving: false }));
    expect(screen.getByText(/Cutover đang hoãn/)).toBeTruthy();
  });

  it("duplicate_warnings ⇒ cảnh báo trùng + gợi ý dùng thay thế (không chặn)", () => {
    renderActions(lifecycleDoc({
      duplicate_warnings: [{
        document_id: 3, display_code: "VB-2025-00031", title: "Quy định cũ", doc_code: "QĐ-01",
        lifecycle_status: "effective", match: ["same_code"], suggest_replacement: true,
        message_vi: "Trùng số hiệu với VB-2025-00031 — văn bản thay thế?",
      }],
    }));
    expect(screen.getByText("Trùng số hiệu với VB-2025-00031 — văn bản thay thế?")).toBeTruthy();
    expect(screen.getByText(/ở ô “Thay cho văn bản”/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Mở văn bản trùng" })).toBeTruthy();
  });
});
