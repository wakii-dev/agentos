import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DocumentRetireDialog } from "@/components/kb/DocumentRetireDialog";
import { kbApi } from "@/lib/kbApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbDocument } from "@/lib/kbTypes";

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

const MANAGED = { ...DOC, lifecycle_status: "effective", row_version: 3 } as KbDocument;

function renderDialog(doc: KbDocument = MANAGED) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onClose = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <DocumentRetireDialog doc={doc} onClose={onClose} />
    </QueryClientProvider>,
  );
  return { onClose };
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("R-2 (#14) / UC5 — hộp xác nhận gỡ văn bản", () => {
  it("hiện “sẽ rút N câu hỏi đáp” lấy từ /dependents trước khi làm gì", async () => {
    vi.mocked(kbApi.documentDependents).mockResolvedValue({
      document_id: 41, faq_published: 2, faq_total: 5, facts: 1,
    });
    renderDialog();
    expect(await screen.findByText("Sẽ rút 2 câu hỏi đáp đang phục vụ nhân viên.")).toBeTruthy();
    expect(screen.getByText(/Tổng 5 câu hỏi đáp dẫn xuất · 1 dữ kiện/)).toBeTruthy();
    expect(kbLifecycleApi.removeDocument).not.toHaveBeenCalled();
  });

  it("không có FAQ đang phục vụ ⇒ nói rõ là không ảnh hưởng", async () => {
    vi.mocked(kbApi.documentDependents).mockResolvedValue({
      document_id: 41, faq_published: 0, faq_total: 0, facts: 0,
    });
    renderDialog();
    expect(await screen.findByText("Không có câu hỏi đáp nào đang phục vụ bị ảnh hưởng.")).toBeTruthy();
  });

  it("gỡ cần lý do, đi removeDocument (không PATCH) và báo số THẬT đã rút", async () => {
    vi.mocked(kbApi.documentDependents).mockResolvedValue({
      document_id: 41, faq_published: 1, faq_total: 1, facts: 0,
    });
    vi.mocked(kbLifecycleApi.removeDocument).mockResolvedValue({
      result: { document_id: 41, from: "effective", to: "removed", retracted_faq: [12], serving: false, journal_id: 1 },
      document: { ...MANAGED, lifecycle_status: "removed" },
    });
    renderDialog();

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

  it("v2: không còn “Ngừng hiệu lực” ở hộp này", async () => {
    vi.mocked(kbApi.documentDependents).mockResolvedValue({
      document_id: 41, faq_published: 0, faq_total: 0, facts: 0,
    });
    renderDialog();
    await screen.findByText("Không có câu hỏi đáp nào đang phục vụ bị ảnh hưởng.");
    expect(screen.queryByText(/Ngừng hiệu lực/)).toBeNull();
  });

  it("/dependents lỗi ⇒ nói rõ là không biết trước, KHÔNG chặn thao tác", async () => {
    vi.mocked(kbApi.documentDependents).mockRejectedValue(new Error("boom"));
    renderDialog();
    expect(await screen.findByText(/không biết trước sẽ rút bao nhiêu/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Gỡ văn bản" })).toBeTruthy();
  });
});
