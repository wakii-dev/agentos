/**
 * Liên kết sâu của màn Quản trị kho văn bản (spec kb-doc-faq-lifecycle R-15, R-19, R-20):
 * `?tab=<id>` chọn tab và đi theo khi đổi tab; `?tab=documents&doc=<id>` (do Cảnh báo và
 * Chỉ số AI sinh) mở thẳng văn bản đó trong tab Văn bản — nối đầu tới cuối qua router thật.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Link, MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { KbAdminPage } from "@/pages/KbAdmin";
import { kbApi } from "@/lib/kbApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { kbWorklistApi } from "@/lib/kbWorklistApi";
import { useCapability } from "@/lib/useCapability";
import { documentHref } from "@/components/kb/QualityDocumentList";

vi.mock("@/lib/useCapability", () => ({ useCapability: vi.fn() }));
vi.mock("@/lib/kbWorklistApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbWorklistApi")>();
  return { ...actual, kbWorklistApi: { ...actual.kbWorklistApi, counts: vi.fn() } };
});
vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return {
    ...actual,
    kbApi: { ...actual.kbApi, listDocuments: vi.fn(), listScopes: vi.fn(), listCategories: vi.fn() },
  };
});
vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return {
    ...actual,
    kbLifecycleApi: {
      ...actual.kbLifecycleApi, listWarnings: vi.fn(), myPermissions: vi.fn(), listCancelReasons: vi.fn(),
    },
  };
});
// Màn chi tiết thật có nhiều truy vấn riêng; ở đây chỉ cần biết văn bản nào được mở.
vi.mock("@/components/kb/DocumentDetailPanel", () => ({
  DocumentDetailPanel: ({ documentId }: { documentId: number }) => <p>Chi tiết văn bản {documentId}</p>,
}));
// Tab Chỉ số AI: chỉ giữ đúng liên kết nó sinh (`documentHref`, dùng thật).
vi.mock("@/components/kb/QualityTab", () => ({
  QualityTab: () => <Link to={documentHref(9)}>Văn bản AI kém</Link>,
}));

function Probe() {
  const loc = useLocation();
  return <output data-testid="url">{loc.pathname + loc.search}</output>;
}

function renderAt(entry: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <Routes><Route path="/kb-admin" element={<><KbAdminPage /><Probe /></>} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const selected = () => screen.getAllByRole("tab").find((t) => t.getAttribute("aria-selected") === "true")?.id;

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(useCapability).mockReturnValue({ allowed: true, resolved: true, loading: false });
  vi.mocked(kbWorklistApi.counts).mockResolvedValue({});
  vi.mocked(kbApi.listDocuments).mockResolvedValue({ documents: [], count: 0, total: 0, limit: 25, offset: 0 });
  vi.mocked(kbApi.listScopes).mockResolvedValue([]);
  vi.mocked(kbApi.listCategories).mockResolvedValue({ categories: [], count: 0, statuses: [] });
  vi.mocked(kbLifecycleApi.myPermissions).mockResolvedValue({
    source: "none", departments: [], admin_read_only: false, notice: "",
  });
  vi.mocked(kbLifecycleApi.listCancelReasons).mockResolvedValue({
    reasons: [], total: 0, statuses: [], seeded_codes: [], always_active: "KHAC",
  });
  vi.mocked(kbLifecycleApi.listWarnings).mockResolvedValue({
    day: "2026-10-27",
    items: [{
      kind: "empty_faq_serving", document_id: 5, display_code: "VB-2026-00005", title: "Quy định thiếu FAQ",
      uploader_username: "nv.hr01", category_id: 1, department_slug: "hr", since: "2026-10-20",
    }],
    counts: { empty_faq_serving: 1 },
  });
});

describe("?tab= — tab nằm trên URL", () => {
  it("không có / id lạ ⇒ Văn bản", async () => {
    renderAt("/kb-admin?tab=khong-co");
    await waitFor(() => expect(selected()).toBe("kb-tab-documents"));
  });

  it("đọc ?tab= khi vào; bấm tab khác ⇒ URL đổi theo (bỏ tham số của tab cũ)", async () => {
    renderAt("/kb-admin?tab=warnings");
    expect(selected()).toBe("kb-tab-warnings");
    fireEvent.click(document.getElementById("kb-tab-faq") as HTMLElement);
    await waitFor(() => expect(screen.getByTestId("url").textContent).toBe("/kb-admin?tab=faq"));
    expect(selected()).toBe("kb-tab-faq");
  });
});

describe("Cảnh báo / Chỉ số AI → Văn bản (?tab=documents&doc=<id>)", () => {
  it("“Mở văn bản” trong tab Cảnh báo ⇒ tab Văn bản mở đúng văn bản đó", async () => {
    renderAt("/kb-admin?tab=warnings");
    fireEvent.click(await screen.findByRole("button", { name: "Mở văn bản: Quy định thiếu FAQ" }));

    await waitFor(() => expect(screen.getByTestId("url").textContent).toBe("/kb-admin?tab=documents&doc=5"));
    expect(selected()).toBe("kb-tab-documents");
    expect(await screen.findByText("Chi tiết văn bản 5")).toBeTruthy();
  });

  it("liên kết của tab Chỉ số AI ⇒ cùng đích", async () => {
    renderAt("/kb-admin?tab=quality");
    fireEvent.click(await screen.findByRole("link", { name: "Văn bản AI kém" }));

    await waitFor(() => expect(screen.getByTestId("url").textContent).toBe("/kb-admin?tab=documents&doc=9"));
    expect(await screen.findByText("Chi tiết văn bản 9")).toBeTruthy();
  });
});
