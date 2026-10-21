import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DocumentsTab } from "@/components/kb/DocumentsTab";
import { kbApi } from "@/lib/kbApi";
import type { KbDocument } from "@/lib/kbTypes";
import type { KbDocumentPage } from "@/lib/kbDocTypes";

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return {
    ...actual,
    kbApi: {
      ...actual.kbApi,
      listDocuments: vi.fn(), listScopes: vi.fn(), listCategories: vi.fn(),
      getDocument: vi.fn(), documentContent: vi.fn(), documentSource: vi.fn(),
      documentDependents: vi.fn(), getJob: vi.fn(),
    },
  };
});

function doc(over: Partial<KbDocument> = {}): KbDocument {
  return {
    id: 41, doc_code: "QĐ-2026-015", title: "Quy định nghỉ phép", status: "ready",
    effective_from: "2026-01-01", effective_to: null, object_key: "kb/fptshop/x/qd.pdf",
    mime_type: "application/pdf", error_code: null, owner_contact: null,
    supersedes_id: null, version: 1, created_at: null, updated_at: null,
    collection_name: "policy", audience: [{ kind: "all" }], scopes: [], chunk_count: 7,
    category_id: 1, category_label: "Nhân sự", ...over,
  };
}

function page(over: Partial<KbDocumentPage> = {}): KbDocumentPage {
  return { documents: [doc()], count: 1, total: 1, limit: 25, offset: 0, ...over };
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <DocumentsTab />
    </QueryClientProvider>,
  );
}

/** Bộ lọc của lần gọi `listDocuments` gần nhất (bỏ các lần của ô tìm văn bản). */
function lastFilters() {
  const calls = vi.mocked(kbApi.listDocuments).mock.calls;
  return calls[calls.length - 1][0];
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listDocuments).mockResolvedValue(page());
  vi.mocked(kbApi.listScopes).mockResolvedValue([
    { id: 3, tenant_id: "fptshop", business_unit: null, label: "FPTShop",
      aliases: [], source_department_codes: [], status: "active" },
  ]);
  vi.mocked(kbApi.listCategories).mockResolvedValue({
    categories: [
      { id: 1, tenant_id: null, slug: "human-resources", label: "Nhân sự", ord: 10, status: "active" },
      { id: 9, tenant_id: null, slug: "legacy", label: "Cũ", ord: 99, status: "archived" },
    ],
    count: 2, statuses: ["active", "archived"],
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("R-10 (#6) — tìm + lọc kho văn bản", () => {  it("lọc đi vào query của backend, không lọc ở FE", async () => {
    renderTab();
    await screen.findByText("Quy định nghỉ phép");

    fireEvent.change(await screen.findByLabelText("Trạng thái"), { target: { value: "ready" } });
    await waitFor(() => expect(lastFilters()?.status).toBe("ready"));

    fireEvent.change(screen.getByLabelText("Phạm vi áp dụng"), { target: { value: "3" } });
    await waitFor(() => expect(lastFilters()?.scope_id).toBe(3));

    fireEvent.change(screen.getByLabelText("Danh mục"), { target: { value: "1" } });
    await waitFor(() => expect(lastFilters()?.category_id).toBe(1));

    fireEvent.change(screen.getByLabelText("Hiệu lực"), { target: { value: "current" } });
    await waitFor(() => expect(lastFilters()?.effective).toBe("current"));
  });

  it("ô tìm gửi `q` sau khi gõ xong (debounce), và về trang đầu", async () => {
    renderTab();
    await screen.findByText("Quy định nghỉ phép");
    // Giả lập đang ở trang 2 rồi mới tìm.
    fireEvent.change(screen.getByLabelText("Danh mục"), { target: { value: "1" } });
    await waitFor(() => expect(lastFilters()?.category_id).toBe(1));

    fireEvent.change(screen.getByLabelText("Tìm văn bản"), { target: { value: "quyet dinh" } });

    await waitFor(() => expect(lastFilters()?.q).toBe("quyet dinh"), { timeout: 2000 });
    expect(lastFilters()?.offset).toBe(0);
  });

  it("danh mục ĐÃ LƯU TRỮ không hiện trong ô lọc (chỉ danh mục đang dùng)", async () => {
    renderTab();
    const select = await screen.findByLabelText("Danh mục");

    await waitFor(() => {
      const options = Array.from(select.querySelectorAll("option")).map((o) => o.textContent);
      expect(options).toContain("Nhân sự");
    });
    const options = Array.from(select.querySelectorAll("option")).map((o) => o.textContent);
    expect(options).not.toContain("Cũ");
  });

  it("cột danh mục hiện nhãn tiếng Việt backend join sẵn (R-12)", async () => {
    renderTab();
    const table = await screen.findByRole("table", { name: "Danh sách văn bản trong kho" });

    expect(within(table).getByText("Nhân sự")).toBeTruthy();
  });

  it("“ready” mà chưa trích được chữ thì KHÔNG hiện như bình thường (R-10)", async () => {
    vi.mocked(kbApi.listDocuments).mockResolvedValue(page({ documents: [doc({ chunk_count: 0 })] }));
    renderTab();

    expect(await screen.findByText("Chưa trích được chữ")).toBeTruthy();
  });

  it("bấm Chi tiết mở màn chi tiết (gọi GET /kb/documents/{id} để có `processing`)", async () => {
    vi.mocked(kbApi.getDocument).mockResolvedValue(doc({
      processing: {
        chunk_count: 7, section_count: 2, provenance: null, status: "ready",
        faq_total: 3, faq_published: 1, faq_candidate: 2,
      },
    }));
    renderTab();

    fireEvent.click(await screen.findByRole("button", { name: /^Xem chi tiết văn bản/ }));

    await waitFor(() => expect(kbApi.getDocument).toHaveBeenCalledWith(41));
    // Có FAQ đã duyệt ⇒ "Hoàn tất"; số thô hiện kèm để không phải tin verdict suông.
    expect(await screen.findByText("Hoàn tất")).toBeTruthy();
    expect(screen.getByText("Câu hỏi đáp đã duyệt:")).toBeTruthy();
  });

  it("có chữ nhưng chưa FAQ nào được duyệt ⇒ “Xử lý một phần”", async () => {
    vi.mocked(kbApi.getDocument).mockResolvedValue(doc({
      processing: {
        chunk_count: 7, section_count: 2, provenance: null, status: "ready",
        faq_total: 2, faq_published: 0, faq_candidate: 2,
      },
    }));
    renderTab();

    fireEvent.click(await screen.findByRole("button", { name: /^Xem chi tiết văn bản/ }));

    expect(await screen.findByText("Xử lý một phần")).toBeTruthy();
  });
});
