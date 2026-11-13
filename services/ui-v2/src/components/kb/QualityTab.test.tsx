import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { QualityTab } from "@/components/kb/QualityTab";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { kbApi } from "@/lib/kbApi";
import { ApiError } from "@/lib/http";
import type { KbQualityBreaches, KbQualityMetrics, KbRatio } from "@/lib/kbLifecycleTypes";

vi.mock("@/lib/kbLifecycleApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/kbLifecycleApi")>();
  return {
    ...actual,
    kbLifecycleApi: {
      ...actual.kbLifecycleApi,
      qualityMetrics: vi.fn(), qualityDocuments: vi.fn(), qualityBreaches: vi.fn(), listCancelReasons: vi.fn(),
      qualityFacets: vi.fn(),
    },
  };
});
vi.mock("@/lib/kbApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, listCategories: vi.fn() } };
});

const caps = vi.hoisted(() => ({ granted: new Set<string>(["kb.admin", "kb.config"]) }));
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: (k: string) => caps.granted.has(k), resolved: true, loading: false }),
  useCapability: (k: string) => ({ allowed: caps.granted.has(k), resolved: true, loading: false }),
}));

const r = (n: number, d: number): KbRatio => ({ numerator: n, denominator: d, value: d ? n / d : null });

function metricsFixture(over: Partial<KbQualityMetrics> = {}): KbQualityMetrics {
  return {
    filters: { since: "2026-09-27T00:00:00Z", until: "2026-10-27T00:00:00Z", model_version: null,
      prompt_version: null, source_kind: null, department: null },
    decided: 40, cancelled: 10, published: 30,
    M1: r(10, 40), M2: r(4, 20), M3: r(0, 0), M3a: { original: r(1, 5), edited: r(0, 0) },
    M4: r(2, 10), M5: r(20, 40), M6: r(10, 30),
    M7: { total: 12, reasons: [
      { code: "KHONG_CO_TRONG_VB", count: 8, share: 8 / 12, counts_for_ai: true },
      { code: "LOI_OCR", count: 4, share: 4 / 12, counts_for_ai: false },
    ] },
    M8: { documents: 1, top: [] }, M9: r(3, 30),
    excluded: { cancel_codes: { LOI_OCR: 4 }, removed_before_decision: 2 },
    flagged_manual_review: { code: "KHAC", count: 2, faq_ids: [5, 6] },
    gate_overridden: { ai: 3, all: 4 },
    excluded_departments: ["eval"],
    ...over,
  };
}

const breaches: KbQualityBreaches = {
  period: "week", today: "2026-10-27",
  items: [
    { kind: "not_supported", metric: "M7", period: "week" },
    { kind: "breach", metric: "M1", period: "week", department: null, max_ratio: 0.25, min_count: 50,
      numerator: 30, denominator: 60, value: 0.5, sample: 60, scope: { since: "2026-10-20", until: "2026-10-27" } },
    { kind: "not_configured", metric: "M9", period: "week" },
  ],
};

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter><QualityTab /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbLifecycleApi.qualityFacets).mockResolvedValue({
    model_versions: ["gemma-4", "qwen3"], prompt_versions: ["faq-v3"], source_kinds: ["TEXT", "OCR"],
    departments: ["hr", "finance"],
  });
  vi.mocked(kbApi.listCategories).mockResolvedValue({
    categories: [{ id: 1, shared: false, slug: "hr-policy", label: "HR", ord: 1, status: "active",
      owner_department_slug: "hr" } as never],
    count: 1, statuses: [],
  });
  vi.mocked(kbLifecycleApi.qualityMetrics).mockResolvedValue(metricsFixture());
  vi.mocked(kbLifecycleApi.qualityBreaches).mockResolvedValue(breaches);
  vi.mocked(kbLifecycleApi.qualityDocuments).mockResolvedValue({
    total: 45, limit: 20, offset: 0,
    items: [{ document_id: 77, title: "Quy chế lương", display_code: "VB-2026-00077", department: "hr",
      M8: r(3, 5), M9: r(0, 0) }],
  });
  vi.mocked(kbLifecycleApi.listCancelReasons).mockResolvedValue({
    reasons: [{ id: 1, shared: true, code: "KHONG_CO_TRONG_VB", label: "Không có trong văn bản",
      counts_for_ai: true, ocr_only: false, requires_note: false, ord: 1, status: "active" }],
    total: 1, statuses: [], seeded_codes: [], always_active: "KHAC",
  });
});
afterEach(() => { vi.restoreAllMocks(); caps.granted = new Set(["kb.admin", "kb.config"]); });

describe("QualityTab — Chỉ số AI (R-19)", () => {
  it("hiện ô M1 với tử/mẫu và ý nghĩa; mẫu 0 hiện '—' chứ không '0 %'", async () => {
    renderTab();
    const m1 = await screen.findByRole("article", { name: /M1 Tỷ lệ huỷ tổng/ });
    expect(within(m1).getByText("25 %")).toBeTruthy();
    expect(within(m1).getByText("10 / 40 FAQ")).toBeTruthy();
    expect(within(m1).getByText(/Chất lượng AI tổng thể/)).toBeTruthy();
    expect(within(m1).getByText(/Vượt ngưỡng tuần gần nhất/)).toBeTruthy();
    const m3 = screen.getByRole("article", { name: /M3 Tỷ lệ Cấp 2 huỷ ở bước 2/ });
    expect(within(m3).getByText("—")).toBeTruthy();
    expect(within(m3).queryByText("0 %")).toBeNull();
  });

  it("vượt cổng + KHAC xem thủ công hiện riêng; M3a tách đôi", async () => {
    renderTab();
    const tile = await screen.findByRole("article", { name: "Vượt cổng" });
    expect(within(tile).getByText("3")).toBeTruthy();
    expect(within(tile).getByText(/mọi nguồn: 4/)).toBeTruthy();
    expect(screen.getByText(/2 FAQ huỷ với mã “KHAC”/)).toBeTruthy();
    expect(screen.getByText("Nguyên bản AI")).toBeTruthy();
    expect(screen.getByText("Đã bị người sửa")).toBeTruthy();
  });

  it("M7: nhãn lý do từ danh mục mã, mã không tính AI được đánh dấu", async () => {
    renderTab();
    const list = await screen.findByRole("list", { name: "Phân bổ lý do huỷ" });
    expect(await within(list).findByText(/Không có trong văn bản/)).toBeTruthy();
    expect(within(list).getByText("không tính vào AI")).toBeTruthy();
  });

  it("M8: dòng văn bản dẫn tới tab Văn bản bằng ?doc=, có phân trang", async () => {
    renderTab();
    const link = await screen.findByRole("link", { name: /VB-2026-00077 · Quy chế lương/ });
    expect(link.getAttribute("href")).toBe("/kb-admin?tab=documents&doc=77");
    await userEvent.click(screen.getByRole("button", { name: "Trang sau" }));
    expect(vi.mocked(kbLifecycleApi.qualityDocuments)).toHaveBeenLastCalledWith(expect.objectContaining({ offset: 20 }));
  });

  it("ngưỡng: tách Vượt ngưỡng / Chưa cấu hình / Không áp dụng, vượt ngưỡng lên đầu", async () => {
    renderTab();
    const list = await screen.findByRole("list", { name: "Kết quả kiểm ngưỡng" });
    const items = within(list).getAllByRole("listitem");
    expect(items[0].textContent).toMatch(/Vượt ngưỡng/);
    expect(items[0].textContent).toMatch(/50 % > ngưỡng 25 %/);
    expect(items[1].textContent).toMatch(/Chưa cấu hình ngưỡng/);
    expect(items[2].textContent).toMatch(/Không áp dụng/);
    await userEvent.click(screen.getByRole("button", { name: "Theo văn bản" }));
    expect(vi.mocked(kbLifecycleApi.qualityBreaches)).toHaveBeenCalledWith("document");
  });

  it("403 FORBIDDEN_DEPARTMENT ⇒ câu giải thích phạm vi phòng ban", async () => {
    vi.mocked(kbLifecycleApi.qualityMetrics).mockRejectedValue(new ApiError(403, "Forbidden", JSON.stringify({
      detail: { error: "FORBIDDEN_DEPARTMENT", department: "hr", message_vi: "x" },
    })));
    renderTab();
    expect(await screen.findByText(/chỉ xem được số liệu của phòng ban mình/)).toBeTruthy();
  });

  it("lọc: chỉ gọi API khi bấm 'Xem chỉ số', gửi đúng tham số", async () => {
    renderTab();
    await screen.findByRole("article", { name: /M1/ });
    // Giá trị ô lọc = qualityFacets (giá trị THẬT trong phạm vi), không gõ tự do.
    await screen.findByRole("option", { name: "gemma-4" });
    expect(screen.getByLabelText("Phiên bản model").tagName).toBe("SELECT");
    expect(screen.getByRole("option", { name: "finance" })).toBeTruthy();
    await userEvent.selectOptions(screen.getByLabelText("Loại nguồn"), "OCR");
    await userEvent.selectOptions(screen.getByLabelText("Phòng ban"), "hr");
    await userEvent.selectOptions(screen.getByLabelText("Phiên bản model"), "gemma-4");
    await userEvent.selectOptions(screen.getByLabelText("Phiên bản prompt"), "faq-v3");
    expect(vi.mocked(kbLifecycleApi.qualityMetrics)).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: "Xem chỉ số" }));
    expect(vi.mocked(kbLifecycleApi.qualityMetrics)).toHaveBeenLastCalledWith(
      expect.objectContaining({
        source_kind: "OCR", department: "hr", model_version: "gemma-4", prompt_version: "faq-v3",
      }),
    );
  });

  it("không có FAQ đã quyết định ⇒ trạng thái trống", async () => {
    vi.mocked(kbLifecycleApi.qualityMetrics).mockResolvedValue(metricsFixture({ decided: 0, M9: r(0, 0) }));
    renderTab();
    expect(await screen.findByText(/Chưa có FAQ nào có quyết định/)).toBeTruthy();
  });
});

describe("v2 R-38 / R-52 — Dashboard AI theo vai", () => {
  it("Quản trị: có ô Phòng ban; tổng mặc định nói rõ không tính phòng eval (OQ-16)", async () => {
    renderTab();
    await screen.findByRole("article", { name: /M1/ });
    expect(screen.getByLabelText("Phòng ban")).toBeTruthy();
    expect(screen.getByRole("form", { name: "Lọc Dashboard AI" })).toBeTruthy();
    expect(screen.getByText(/Tổng mặc định không tính phòng ban eval/)).toBeTruthy();
    expect(screen.getByText(/phòng ban: tất cả/)).toBeTruthy();
  });

  it("Cấp 1 / Cấp 2 (không kb.config): KHÔNG có ô Phòng ban, số liệu theo phòng mình", async () => {
    caps.granted = new Set(["kb.admin"]);
    renderTab();
    await screen.findByRole("article", { name: /M1/ });
    expect(screen.queryByLabelText("Phòng ban")).toBeNull();
    expect(screen.getByText(/phòng ban: theo phòng ban của anh chị/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Xem chỉ số" }));
    expect(vi.mocked(kbLifecycleApi.qualityMetrics)).toHaveBeenLastCalledWith(
      expect.objectContaining({ department: undefined }));
  });

  it("lọc riêng một phòng (không còn phòng bị loại) ⇒ không có ghi chú loại trừ", async () => {
    vi.mocked(kbLifecycleApi.qualityMetrics).mockResolvedValue(metricsFixture({ excluded_departments: [] }));
    renderTab();
    await screen.findByRole("article", { name: /M1/ });
    expect(screen.queryByText(/không tính phòng ban eval/)).toBeNull();
  });
});
