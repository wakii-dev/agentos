import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DocumentRetireDialog } from "@/components/kb/DocumentRetireDialog";
import { kbApi } from "@/lib/kbApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbDocument } from "@/lib/kbTypes";
import type { KbDocumentPatchResult } from "@/lib/kbDocTypes";

// Giữ nhãn/parse lỗi thật, chỉ chặn phần gọi mạng (cùng cách các test tab Văn bản làm).
vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return {
    ...actual,
    kbApi: { ...actual.kbApi, documentDependents: vi.fn(), patchDocument: vi.fn() },
  };
});
vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return { ...actual, kbLifecycleApi: { ...actual.kbLifecycleApi, removeDocument: vi.fn() } };
});

const DOC: KbDocument = {
  id: 41, doc_code: "QĐ-2026-015", title: "Quy định nghỉ phép", status: "ready",
  effective_from: "2026-01-01", effective_to: null, object_key: "kb/fptshop/x/qd.pdf",
  mime_type: "application/pdf", error_code: null, owner_contact: null,
  supersedes_id: null, version: 1, created_at: null, updated_at: null,
  collection_name: "policy", audience: [{ kind: "all" }], scopes: [], chunk_count: 7,
};

function patchResult(over: Partial<KbDocumentPatchResult> = {}): KbDocumentPatchResult {
  return { ...DOC, retracted_faq_ids: [], retract_reason: null, ...over };
}

function renderDialog(mode: "archive" | "expire" = "archive", doc: KbDocument = DOC) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onClose = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <DocumentRetireDialog doc={doc} mode={mode} onClose={onClose} />
    </QueryClientProvider>,
  );
  return { onClose };
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("R-2 (#14) — hộp xác nhận gỡ văn bản", () => {
  it("hiện “sẽ rút N câu hỏi đáp” lấy từ /dependents trước khi làm gì", async () => {
    vi.mocked(kbApi.documentDependents).mockResolvedValue({
      document_id: 41, faq_published: 2, faq_total: 5, facts: 1,
    });
    renderDialog();

    expect(await screen.findByText("Sẽ rút 2 câu hỏi đáp đang phục vụ nhân viên.")).toBeTruthy();
    expect(screen.getByText(/Tổng 5 câu hỏi đáp dẫn xuất · 1 dữ kiện/)).toBeTruthy();
    // Chỉ ĐỌC khi mở hộp: chưa PATCH gì tới khi người dùng xác nhận.
    expect(kbApi.patchDocument).not.toHaveBeenCalled();
  });

  it("không có FAQ đang phục vụ ⇒ nói rõ là không ảnh hưởng, không hiện “sẽ rút 0”", async () => {
    vi.mocked(kbApi.documentDependents).mockResolvedValue({
      document_id: 41, faq_published: 0, faq_total: 0, facts: 0,
    });
    renderDialog();

    expect(await screen.findByText("Không có câu hỏi đáp nào đang phục vụ bị ảnh hưởng.")).toBeTruthy();
  });

  it("xác nhận ⇒ PATCH status=archived rồi báo số THẬT backend đã rút", async () => {
    vi.mocked(kbApi.documentDependents).mockResolvedValue({
      document_id: 41, faq_published: 2, faq_total: 5, facts: 0,
    });
    vi.mocked(kbApi.patchDocument).mockResolvedValue(
      patchResult({ status: "archived", retracted_faq_ids: [12, 15], retract_reason: "source_not_effective" }),
    );
    renderDialog();

    fireEvent.click(await screen.findByRole("button", { name: "Gỡ văn bản" }));

    await waitFor(() => expect(kbApi.patchDocument).toHaveBeenCalledWith(41, { status: "archived" }));
    // Số hiện ra là `retracted_faq_ids.length` của response, KHÔNG phải số đã đọc trước đó.
    expect(await screen.findByText("Đã thực hiện — rút 2 câu hỏi đáp dẫn xuất từ văn bản này.")).toBeTruthy();
  });

  it("chế độ “ngừng hiệu lực” gửi effective_to (không archive)", async () => {
    vi.mocked(kbApi.documentDependents).mockResolvedValue({
      document_id: 41, faq_published: 1, faq_total: 1, facts: 0,
    });
    vi.mocked(kbApi.patchDocument).mockResolvedValue(patchResult({ retracted_faq_ids: [12] }));
    renderDialog("expire");

    fireEvent.click(await screen.findByRole("button", { name: "Ngừng hiệu lực hôm nay" }));

    await waitFor(() => expect(kbApi.patchDocument).toHaveBeenCalledTimes(1));
    const body = vi.mocked(kbApi.patchDocument).mock.calls[0][1];
    expect(body.status).toBeUndefined();
    expect(body.effective_to).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("/dependents lỗi ⇒ nói rõ là không biết trước, KHÔNG chặn thao tác", async () => {
    vi.mocked(kbApi.documentDependents).mockRejectedValue(new Error("boom"));
    renderDialog();

    expect(await screen.findByText(/không biết trước sẽ rút bao nhiêu/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Gỡ văn bản" })).toBeTruthy();
  });
});

// spec kb-doc-faq-lifecycle UC5: văn bản theo vòng đời KHÔNG đi PATCH (server trả 409
// USE_LIFECYCLE_ROUTE) mà đi POST …/remove với lý do bắt buộc + row_version.
describe("UC5 — văn bản theo vòng đời", () => {
  const MANAGED = { ...DOC, lifecycle_status: "effective", row_version: 3 } as KbDocument;

  it("gỡ cần lý do, đi removeDocument (không PATCH)", async () => {
    vi.mocked(kbApi.documentDependents).mockResolvedValue({
      document_id: 41, faq_published: 1, faq_total: 1, facts: 0,
    });
    vi.mocked(kbLifecycleApi.removeDocument).mockResolvedValue({
      result: { document_id: 41, from: "effective", to: "removed", retracted_faq: [12], serving: false, journal_id: 1 },
      document: { ...MANAGED, lifecycle_status: "removed" },
    });
    renderDialog("archive", MANAGED);

    const btn = await screen.findByRole("button", { name: "Gỡ văn bản" }) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/Lý do gỡ/), { target: { value: "Hết dùng" } });
    fireEvent.click(btn);

    await waitFor(() => expect(kbLifecycleApi.removeDocument).toHaveBeenCalledWith(41, {
      reason: "Hết dùng", row_version: 3,
    }));
    expect(kbApi.patchDocument).not.toHaveBeenCalled();
    expect(await screen.findByText("Đã thực hiện — rút 1 câu hỏi đáp dẫn xuất từ văn bản này.")).toBeTruthy();
  });

  it("“ngừng hiệu lực hôm nay” không áp — chỉ sang Sửa ngày, không có nút thực hiện", async () => {
    vi.mocked(kbApi.documentDependents).mockResolvedValue({
      document_id: 41, faq_published: 0, faq_total: 0, facts: 0,
    });
    renderDialog("expire", MANAGED);
    expect(await screen.findByText(/Dùng “Sửa ngày”/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Ngừng hiệu lực hôm nay|Gỡ văn bản/ })).toBeNull();
  });
});
