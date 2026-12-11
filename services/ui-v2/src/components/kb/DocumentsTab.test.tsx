import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { DocumentsTab } from "@/components/kb/DocumentsTab";
import { kbApi } from "@/lib/kbApi";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { kbWorklistApi } from "@/lib/kbWorklistApi";
import type { KbDocumentPage, KbLifecycleDocument } from "@/lib/kbDocTypes";
import type { KbWarningItem } from "@/lib/kbLifecycleTypes";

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
vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return {
    ...actual,
    kbLifecycleApi: { ...actual.kbLifecycleApi, myPermissions: vi.fn(), listWarnings: vi.fn() },
  };
});
vi.mock("@/lib/kbWorklistApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbWorklistApi")>();
  return { ...actual, kbWorklistApi: { ...actual.kbWorklistApi, counts: vi.fn() } };
});
vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return { ...actual, kbFaqApi: { ...actual.kbFaqApi, listFaq: vi.fn() } };
});

const COUNTS = { open: 1, pending: 1, approved: 3, cancelled: 0, removed: 0, blocked: 0, unresolved: 0, served: 3, total: 5 };

function doc(over: Partial<KbLifecycleDocument> = {}): KbLifecycleDocument {
  return {
    id: 41, doc_code: "QĐ-2026-015", title: "Quy định nghỉ phép", status: "ready",
    effective_from: "2026-01-01", effective_to: null, object_key: "kb/fptshop/x/qd.pdf",
    mime_type: "application/pdf", error_code: null, owner_contact: null,
    supersedes_id: null, version: 1, created_at: null, updated_at: null,
    collection_name: "policy", audience: [{ kind: "all" }], scopes: [{ id: 3, label: "FPTShop" }],
    chunk_count: 7, category_id: 1, category_label: "Nhân sự",
    lifecycle_status: "effective", serving: true, display_code: "VB-2026-00041", file_revision: 1,
    row_version: 2, faq_counts: COUNTS, allowed_actions: [], processing_warning: null, ...over,
  };
}

function page(docs: KbLifecycleDocument[] = [doc()]): KbDocumentPage {
  return { documents: docs, count: docs.length, total: docs.length, limit: 25, offset: 0 };
}

function warning(document_id: number, kind: KbWarningItem["kind"]): KbWarningItem {
  return {
    kind, document_id, display_code: `VB-2026-000${document_id}`, title: `Văn bản ${document_id}`,
    uploader_username: "hr.author", category_id: 1, department_slug: "hr", since: "2026-10-20",
  };
}

function SearchProbe() {
  return <output data-testid="search">{useLocation().search}</output>;
}

function renderTab(entry = "/kb-admin?tab=documents") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <DocumentsTab />
        <SearchProbe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const lastFilters = () => {
  const calls = vi.mocked(kbApi.listDocuments).mock.calls;
  return calls[calls.length - 1][0];
};
const search = () => screen.getByTestId("search").textContent;

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbLifecycleApi.myPermissions).mockResolvedValue({
    source: "groups", departments: [{ department: "hr", level: "lead" }, { department: "finance", level: "author" }],
    admin_read_only: false, notice: "Quyền lấy từ hệ thống định danh — nhờ quản trị Keycloak để đổi.",
  });
  vi.mocked(kbLifecycleApi.listWarnings).mockResolvedValue({
    day: "2026-10-28", items: [warning(41, "ocr_over_sla"), warning(41, "empty_faq_serving"), warning(52, "faq_over_sla")],
    counts: { ocr_over_sla: 1, empty_faq_serving: 1, faq_over_sla: 1 },
  });
  vi.mocked(kbWorklistApi.counts).mockResolvedValue({});
  vi.mocked(kbApi.listDocuments).mockResolvedValue(page());
  vi.mocked(kbApi.listScopes).mockResolvedValue([
    { id: 3, shared: false, business_unit: null, label: "FPTShop", aliases: [], source_department_codes: [], status: "active" },
  ]);
  vi.mocked(kbApi.listCategories).mockResolvedValue({
    categories: [
      { id: 1, shared: true, slug: "human-resources", label: "Nhân sự", ord: 10, status: "active",
        owner_department_slug: "hr" },
      { id: 9, shared: true, slug: "legacy", label: "Cũ", ord: 99, status: "archived" },
      { id: 4, shared: false, slug: "accounting", label: "Kế toán", ord: 20, status: "active",
        owner_department_slug: "finance-accounting" },
    ],
    count: 3, statuses: ["active", "archived"],
  });
  vi.mocked(kbFaqApi.listFaq).mockResolvedValue({ faq: [], retract_threshold: 3, retract_window_days: 30 });
  vi.mocked(kbApi.documentContent).mockResolvedValue({
    document_id: 41, sections: [], count: 0, limit: 10, offset: 0, total: 0, chunk_total: 0,
  });
});

describe("R-49 — lọc danh sách văn bản (backend lọc)", () => {
  it("Trạng thái = trạng thái văn bản (lifecycle_status); phạm vi, danh mục, hiệu lực đi vào query", async () => {
    renderTab();
    await screen.findByText("Quy định nghỉ phép");
    fireEvent.change(screen.getByLabelText("Trạng thái"), { target: { value: "ocr_review" } });
    await waitFor(() => expect(lastFilters()?.lifecycle_status).toBe("ocr_review"));
    fireEvent.change(screen.getByLabelText("Phạm vi áp dụng"), { target: { value: "3" } });
    await waitFor(() => expect(lastFilters()?.scope_id).toBe(3));
    fireEvent.change(screen.getByLabelText("Danh mục"), { target: { value: "1" } });
    await waitFor(() => expect(lastFilters()?.category_id).toBe(1));
    fireEvent.change(screen.getByLabelText("Hiệu lực"), { target: { value: "current" } });
    await waitFor(() => expect(lastFilters()?.effective).toBe("current"));
  });

  it("ô Trạng thái không còn “Chỉ có liên kết” / trạng thái xử lý", async () => {
    renderTab();
    const select = await screen.findByLabelText("Trạng thái");
    const options = Array.from(select.querySelectorAll("option")).map((o) => o.textContent);
    expect(options).toContain("Chờ duyệt OCR");
    expect(options).not.toContain("Chỉ có liên kết");
    expect(options).not.toContain("Lỗi xử lý");
  });

  it("ô tìm gửi `q` sau khi gõ xong (debounce), về trang đầu", async () => {
    renderTab();
    await screen.findByText("Quy định nghỉ phép");
    fireEvent.change(screen.getByLabelText("Tìm văn bản"), { target: { value: "quyet dinh" } });
    await waitFor(() => expect(lastFilters()?.q).toBe("quyet dinh"), { timeout: 2000 });
    expect(lastFilters()?.offset).toBe(0);
  });

  it("danh mục ĐÃ LƯU TRỮ không hiện trong ô lọc", async () => {
    renderTab();
    const select = await screen.findByLabelText("Danh mục");
    await waitFor(() => expect(Array.from(select.querySelectorAll("option")).map((o) => o.textContent)).toContain("Nhân sự"));
    expect(Array.from(select.querySelectorAll("option")).map((o) => o.textContent)).not.toContain("Cũ");
  });
});

describe("R-49 — danh sách phẳng", () => {
  it("đúng 7 cột theo thứ tự mockup, không còn cây FAQ", async () => {
    renderTab();
    const table = await screen.findByRole("table", { name: "Danh sách văn bản" });
    const headers = within(table).getAllByRole("columnheader").map((h) => h.textContent);
    expect(headers).toEqual(["Văn bản", "Trạng thái", "Danh mục", "Phạm vi áp dụng", "Hiệu lực", "Quyền xem", "Thao tác"]);
    expect(screen.queryByRole("button", { name: /^Mở FAQ của/ })).toBeNull();
    const row = screen.getByTestId("doc-row-41");
    expect(within(row).getByText("Nhân sự")).toBeTruthy();
    expect(within(row).getByText("FPTShop")).toBeTruthy();
    expect(within(row).getByText("01/01/2026 → vô thời hạn")).toBeTruthy();
    expect(within(row).getByText("Tất cả trong tenant")).toBeTruthy();
    expect(within(row).getByText(/5 FAQ còn hoạt động/)).toBeTruthy();
  });

  it("§6 #3: “● Đang tra cứu” và “n FAQ” luôn ở 2 dòng riêng", async () => {
    renderTab();
    const cell = await screen.findByTestId("doc-status-41");
    const serving = within(cell).getByText("● Đang tra cứu");
    const count = within(cell).getByText("3 FAQ");
    expect(serving).not.toBe(count);
    expect(serving.tagName).toBe("P");
    expect(count.tagName).toBe("P");
  });

  it("chưa tra cứu ⇒ “Chưa tra cứu”", async () => {
    vi.mocked(kbApi.listDocuments).mockResolvedValue(page([doc({ serving: false, lifecycle_status: "pending_effective" })]));
    renderTab();
    expect(within(await screen.findByTestId("doc-status-41")).getByText("Chưa tra cứu")).toBeTruthy();
  });

  it("§6 #2: cảnh báo ở dòng ⚠ dưới tên (cái đầu + “(+n)”), KHÔNG ở cột Trạng thái", async () => {
    vi.mocked(kbApi.listDocuments).mockResolvedValue(page([doc({
      lifecycle_status: "ocr_review", serving: false, status: "failed", ai_no_faq: true,
    })]));
    renderTab();
    const warn = await screen.findByTestId("doc-warning-41");
    expect(warn.textContent).toBe("⚠ Chờ duyệt OCR (+2)");
    const cell = screen.getByTestId("doc-status-41");
    expect(cell.textContent).not.toMatch(/Xử lý một phần|AI không sinh FAQ|Lỗi xử lý/);
  });

  it("đang tra cứu nhưng 0 FAQ Đã duyệt ⇒ ⚠ đỏ", async () => {
    vi.mocked(kbApi.listDocuments).mockResolvedValue(page([doc({ faq_counts: { ...COUNTS, approved: 0, served: 0 } })]));
    renderTab();
    expect((await screen.findByTestId("doc-warning-41")).textContent).toBe("⚠ Đang tra cứu nhưng 0 FAQ Đã duyệt");
  });

  it("R-29: “Xử lý một phần” ở dòng ⚠ riêng + số bảng bị giữ + link sang Bảng bị giữ lọc theo văn bản", async () => {
    vi.mocked(kbApi.listDocuments).mockResolvedValue(page([doc({
      processing_warning: { pages_unextracted: 0, figures_unextracted: 0, tables_quarantined: 1 },
    })]));
    renderTab();
    const line = await screen.findByTestId("doc-partial-41");
    expect(line.textContent).toMatch(/Xử lý một phần — 1 bảng bị giữ/);
    expect(screen.queryByTestId("doc-warning-41")).toBeNull();
    fireEvent.click(within(line).getByRole("button", { name: "Xem Bảng bị giữ" }));
    await waitFor(() => expect(search()).toBe("?tab=quarantine&document_id=41"));
  });

  it("R-29: chưa có FAQ duyệt nhưng không thiếu trang / bảng ⇒ KHÔNG có “Xử lý một phần”", async () => {
    vi.mocked(kbApi.listDocuments).mockResolvedValue(page([doc({
      serving: false, faq_counts: { ...COUNTS, approved: 0, served: 0 }, processing_warning: null,
    })]));
    renderTab();
    await screen.findByTestId("doc-row-41");
    expect(screen.queryByText(/Xử lý một phần/)).toBeNull();
  });
});

describe("R-30 / §6 #1 — danh sách không có nút duyệt / từ chối OCR", () => {
  const OCR = doc({
    lifecycle_status: "ocr_review", serving: false, allowed_actions: ["ocr_approve", "ocr_reject", "ocr_edit", "dates"],
  });

  it("chỉ có “Đọc nội dung để duyệt OCR”; bấm ⇒ trang chi tiết mở đúng tab “Nội dung đã trích”", async () => {
    vi.mocked(kbApi.listDocuments).mockResolvedValue(page([OCR]));
    vi.mocked(kbApi.getDocument).mockResolvedValue(OCR);
    renderTab();
    const row = await screen.findByTestId("doc-row-41");
    expect(within(row).queryByRole("button", { name: /^Duyệt|Từ chối/ })).toBeNull();
    fireEvent.click(within(row).getByRole("button", { name: /^Đọc nội dung để duyệt OCR/ }));
    await waitFor(() => expect(search()).toBe("?tab=documents&doc=41&doc_view=content"));
    const tab = await screen.findByRole("tab", { name: "Nội dung đã trích" });
    expect(tab.getAttribute("aria-selected")).toBe("true");
    expect(await screen.findByTestId("doc-ocr-review")).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Duyệt văn bản OCR/ })).toBeTruthy();
  });

  it("không có quyền OCR ⇒ không có nút đọc để duyệt", async () => {
    vi.mocked(kbApi.listDocuments).mockResolvedValue(page([doc({ lifecycle_status: "ocr_review", allowed_actions: [] })]));
    renderTab();
    const row = await screen.findByTestId("doc-row-41");
    expect(within(row).queryByRole("button", { name: /Đọc nội dung/ })).toBeNull();
  });

  it("“Xác nhận thay thế” (Cấp 2) có trên dòng; “Từ chối thay thế” chỉ ở trang chi tiết", async () => {
    vi.mocked(kbApi.listDocuments).mockResolvedValue(page([doc({
      supersedes_id: 3, replace_confirmed: false, allowed_actions: ["replacement_confirm", "replacement_reject"],
    })]));
    renderTab();
    const row = await screen.findByTestId("doc-row-41");
    expect(within(row).getByRole("button", { name: /^Xác nhận văn bản mới .* thay văn bản cũ$/ })).toBeTruthy();
    expect(within(row).queryByRole("button", { name: /^Từ chối để văn bản mới .* thay văn bản cũ$/ })).toBeNull();
    expect(within(row).getByText("⚠ Chờ Trưởng bộ phận xác nhận văn bản này thay văn bản cũ")).toBeTruthy();
  });
});

describe("R-48 — chip “Cần xử lý · n” (dùng lại /kb/warnings)", () => {
  it("n = số văn bản khác nhau có cảnh báo; bật ⇒ danh sách cảnh báo thay bảng", async () => {
    renderTab();
    const chip = await screen.findByTestId("doc-needs-action");
    await waitFor(() => expect(chip.textContent).toBe("Cần xử lý · 2"));
    fireEvent.click(chip);
    expect(chip.getAttribute("aria-pressed")).toBe("true");
    expect(await screen.findByRole("list", { name: "Danh sách cảnh báo" })).toBeTruthy();
    expect(screen.queryByRole("table", { name: "Danh sách văn bản" })).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: "Mở văn bản: Văn bản 52" })[0]);
    await waitFor(() => expect(search()).toBe("?tab=documents&doc=52"));
  });
});

describe("#3123 — chip “Chờ duyệt OCR · n” = badge của tab", () => {
  it("badge có việc ⇒ chip mang đúng số đó; bấm ⇒ lọc Trạng thái = Chờ duyệt OCR, về trang đầu; bấm lại ⇒ bỏ lọc", async () => {
    vi.mocked(kbWorklistApi.counts).mockResolvedValue({ documents: 3, faq: 7 });
    renderTab();
    const chip = await screen.findByTestId("doc-ocr-review-chip");
    expect(chip.textContent).toBe("Chờ duyệt OCR · 3");
    expect(chip.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(chip);
    // #3125: chip gửi đúng điều kiện badge đếm — trạng thái + phòng ban của người xem.
    await waitFor(() => expect(lastFilters()).toMatchObject({ lifecycle_status: "ocr_review", my_departments: true, offset: 0 }));
    expect(screen.getByTestId("doc-ocr-review-chip").getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByTestId("doc-ocr-review-chip"));
    await waitFor(() => expect(lastFilters()?.lifecycle_status).toBeUndefined());
    expect(lastFilters()?.my_departments).toBeUndefined();
  });

  it("#3125: chip đang bật — lọc khác (danh mục) giữ phạm vi của chip; đổi Trạng thái ⇒ bỏ phạm vi", async () => {
    vi.mocked(kbWorklistApi.counts).mockResolvedValue({ documents: 3 });
    renderTab();
    fireEvent.click(await screen.findByTestId("doc-ocr-review-chip"));
    await waitFor(() => expect(lastFilters()?.my_departments).toBe(true));
    fireEvent.change(screen.getByLabelText("Danh mục"), { target: { value: "1" } });
    await waitFor(() => expect(lastFilters()).toMatchObject({ category_id: 1, lifecycle_status: "ocr_review", my_departments: true }));
    fireEvent.change(screen.getByLabelText("Trạng thái"), { target: { value: "effective" } });
    await waitFor(() => expect(lastFilters()).toMatchObject({ lifecycle_status: "effective" }));
    expect(lastFilters()?.my_departments).toBeUndefined();
    expect(screen.getByTestId("doc-ocr-review-chip").getAttribute("aria-pressed")).toBe("false");
  });

  it("badge không có việc ⇒ không có chip", async () => {
    renderTab();
    await screen.findByTestId("doc-needs-action");
    await waitFor(() => expect(kbWorklistApi.counts).toHaveBeenCalled());
    expect(screen.queryByTestId("doc-ocr-review-chip")).toBeNull();
  });

  it("danh sách lên trước: không còn biểu mẫu nằm sẵn trên trang", async () => {
    renderTab();
    await screen.findByTestId("doc-needs-action");
    expect(screen.queryByLabelText("Tệp văn bản")).toBeNull();
  });
});

describe("Biểu mẫu tải lên theo vai", () => {
  it("Quản trị chỉ xem (admin_read_only) ⇒ không có biểu mẫu tải lên", async () => {
    vi.mocked(kbLifecycleApi.myPermissions).mockResolvedValue({
      source: "none", departments: [], admin_read_only: true, notice: "Quản trị nền tảng chỉ xem.",
    });
    renderTab();
    expect(await screen.findByText("Quản trị: chỉ xem + cấu hình")).toBeTruthy();
    expect(screen.queryByText("Thêm văn bản")).toBeNull();
  });

  it("Cấp 1 / Cấp 2 ⇒ có biểu mẫu", async () => {
    renderTab();
    expect(await screen.findByText("Thêm văn bản")).toBeTruthy();
  });

  it("R-4: ô danh mục chỉ có danh mục của phòng ban người xem có cấp", async () => {
    renderTab();
    fireEvent.click(await screen.findByRole("button", { name: "Thêm văn bản" }));
    const picker = await screen.findByLabelText(/^Danh mục nghiệp vụ/);
    await waitFor(() => expect(within(picker).queryByRole("option", { name: "Nhân sự" })).toBeTruthy());
    expect(within(picker).queryByRole("option", { name: "Kế toán" })).toBeNull();
    expect(within(picker).queryByRole("option", { name: "Cũ" })).toBeNull();
  });
});

describe("Liên kết sâu `?doc=<id>`", () => {
  it("URL có ?doc= ⇒ mở thẳng chi tiết; “Về danh sách” bỏ tham số, giữ tab", async () => {
    vi.mocked(kbApi.getDocument).mockResolvedValue(doc());
    renderTab("/kb-admin?tab=documents&doc=41&doc_view=source");
    await waitFor(() => expect(kbApi.getDocument).toHaveBeenCalledWith(41));
    fireEvent.click(await screen.findByRole("button", { name: /Về danh sách/ }));
    await waitFor(() => expect(search()).toBe("?tab=documents"));
    expect(await screen.findByTestId("doc-row-41")).toBeTruthy();
  });

  it("bấm Chi tiết ⇒ URL mang ?doc=<id>", async () => {
    vi.mocked(kbApi.getDocument).mockResolvedValue(doc());
    renderTab();
    fireEvent.click(await screen.findByRole("button", { name: /^Xem chi tiết văn bản/ }));
    await waitFor(() => expect(search()).toBe("?tab=documents&doc=41"));
  });

  it("?doc= không phải số ⇒ bỏ qua, hiện danh sách", async () => {
    renderTab("/kb-admin?tab=documents&doc=abc");
    expect(await screen.findByTestId("doc-row-41")).toBeTruthy();
    expect(kbApi.getDocument).not.toHaveBeenCalled();
  });
});

describe("ADR-0097 — “Quyền của tôi” chỉ đọc ở đầu tab Văn bản", () => {
  it("hiện cấp theo từng phòng ban + ghi chú do FE dịch (không in chuỗi cố định của server), không có ô sửa", async () => {
    renderTab();
    const card = await screen.findByTestId("kb-my-permissions");
    await waitFor(() => expect(within(card).getByText(/Trưởng bộ phận \(Cấp 2\)/)).toBeTruthy());
    expect(within(card).getByText(/liên hệ quản trị định danh \(SSO\/IAM\)/)).toBeTruthy();
    expect(within(card).queryByText(/nhờ quản trị Keycloak/)).toBeNull();
    expect(within(card).queryAllByRole("button")).toHaveLength(0);
  });
});
