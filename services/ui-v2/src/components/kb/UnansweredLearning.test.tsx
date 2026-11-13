/**
 * Tab "Câu chưa trả lời được" — phần vòng tự học (spec kb-learning-loop R-1, R-2, R-3, R-5).
 * Mock ở biên `lib/http.call`, client thật ⇒ chốt luôn URL/tham số với backend.
 *  - nhóm: nhãn từ từ vựng API, bảng theo ngày, bấm nhóm ⇒ `?group=` xuống backend;
 *  - "Chẩn đoán" mở trace của đúng dòng; "Đánh dấu ca kiểm" ⇒ POST cases (409 nói rõ);
 *  - "Lỗ hổng nội dung" = cùng danh sách với `group=content_gap` cố định;
 *  - mục con nằm trên `?view=`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { UnansweredTab } from "@/components/kb/UnansweredTab";
import { ApiError, call } from "@/lib/http";
import type { KbUnansweredRow } from "@/lib/kbFaqTypes";

vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: vi.fn() };
});
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: () => true, resolved: true, loading: false }),
  useCapability: () => ({ allowed: true, resolved: true, loading: false }),
}));

const GROUPS = {
  days: 3, since: "2026-10-27", until: "2026-10-29", version: "2026-10-29.2",
  groups: [{ code: "content_gap", label: "Thiếu nội dung" }, { code: "verifier_reject", label: "Bộ kiểm chứng bác câu trả lời" }],
  counts: [{ day: "2026-10-28", group: "content_gap", count: 4 }, { day: "2026-10-29", group: null, count: 2 }],
  totals: { content_gap: 4, undiagnosed: 2 },
};

const row = (over: Partial<KbUnansweredRow> = {}): KbUnansweredRow => ({
  id: 1, question_redacted: "phụ cấp ăn trưa bao nhiêu", reason: "composer_no_answer",
  stopped_at_tier: "T2", top_score: 0.4, created_at: "2026-10-28T09:00:00Z", resolved_at: null,
  category_id: 11, category_label: "Nhân sự", diagnosis_group: "content_gap", ...over,
});

let markError: unknown = null;
function routeCalls(rows: KbUnansweredRow[] = [row()]) {
  const seen: { path: string; opts?: { method?: string; body?: unknown } }[] = [];
  vi.mocked(call).mockImplementation(async (path: string, opts?: { method?: string; body?: unknown }) => {
    seen.push({ path, opts });
    if (path.startsWith("/kb/unanswered/groups")) return GROUPS as never;
    if (/^\/kb\/unanswered\/\d+\/diagnosis/.test(path)) {
      return {
        id: 1, reason: "composer_no_answer", stopped_at_tier: "T2", created_at: "2026-10-28T09:00:00Z",
        diagnosis_group: "content_gap", diagnosis_version: "1/2026-10-29.2",
        diagnosis: {
          stages: ["intent", "retrieval", "compose"], retrieval: { count: 1, hits: [{ chunk_id: 501, document_id: 7, score: 0.61 }] },
          stop: { stage: "compose", reason: "composer_no_answer" }, backends: { rerank_status: "misconfigured" },
        },
      } as never;
    }
    if (path.startsWith("/kb/unanswered")) return { unanswered: rows, count: rows.length, total: rows.length, limit: 100, reasons: [] } as never;
    if (path === "/kb/regression/cases" && opts?.method === "POST") {
      if (markError) throw markError;
      return { case: { id: 31 } } as never;
    }
    if (path === "/kb/me/permissions") return { source: "none", departments: [], admin_read_only: false, notice: "" } as never;
    if (path.startsWith("/kb/categories")) {
      return { categories: [{ id: 11, shared: false, slug: "hr", label: "Nhân sự", ord: 1, status: "active", owner_department_slug: "human-resources" }], count: 1, statuses: [] } as never;
    }
    if (path.startsWith("/kb/regression/")) return { cases: [], has_more: false, next_cursor: null, runs: [] } as never;
    throw new Error(`đường dẫn không mong đợi: ${path}`);
  });
  return seen;
}

function renderAt(url: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}><UnansweredTab /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => { vi.clearAllMocks(); markError = null; });

describe("R-2 — nhóm nguyên nhân", () => {
  it("cột nhóm + bảng theo ngày dùng nhãn của API; bấm nhóm ⇒ group= xuống backend", async () => {
    const seen = routeCalls();
    renderAt("/kb-admin?tab=unanswered");
    const table = await screen.findByRole("table", { name: /chưa trả lời được/ });
    expect(within(table).getByText("Thiếu nội dung")).toBeTruthy();
    const summary = screen.getByRole("table", { name: /theo nhóm nguyên nhân/ });
    expect(within(summary).getByText("Chưa chẩn đoán")).toBeTruthy();
    expect(within(summary).getByLabelText("2026-10-28: 4 câu")).toBeTruthy();

    fireEvent.click(within(summary).getByRole("button", { name: "Thiếu nội dung" }));
    await waitFor(() => expect(seen.some((s) => s.path.startsWith("/kb/unanswered?") && s.path.includes("group=content_gap"))).toBe(true));
    expect((screen.getByLabelText("Nhóm nguyên nhân") as HTMLSelectElement).value).toBe("content_gap");
  });
});

describe("R-1 / R-3 — chẩn đoán + ca kiểm", () => {
  it("Chẩn đoán mở trace của đúng dòng (mã, không chữ)", async () => {
    const seen = routeCalls();
    renderAt("/kb-admin?tab=unanswered");
    fireEvent.click(await screen.findByRole("button", { name: "Xem chẩn đoán câu #1" }));
    const dialog = await screen.findByRole("dialog", { name: "Chẩn đoán câu #1" });
    expect(seen.some((s) => s.path === "/kb/unanswered/1/diagnosis")).toBe(true);
    expect(await within(dialog).findByText("intent → retrieval → compose")).toBeTruthy();
    expect(within(dialog).getByText("#501")).toBeTruthy();
    expect(within(dialog).getByText("Cấu hình sai")).toBeTruthy();
  });

  it("Đánh dấu ca kiểm ⇒ POST cases với kỳ vọng đã chọn", async () => {
    const seen = routeCalls();
    renderAt("/kb-admin?tab=unanswered");
    fireEvent.click(await screen.findByRole("button", { name: "Đánh dấu ca kiểm cho câu #1" }));
    const dialog = await screen.findByRole("dialog", { name: "Đánh dấu ca kiểm" });
    fireEvent.click(within(dialog).getByLabelText(/Hỏi lại/));
    fireEvent.click(within(dialog).getByRole("button", { name: "Lưu ca kiểm" }));
    await waitFor(() => expect(screen.getByText(/Đã lưu ca kiểm #31/)).toBeTruthy());
    const post = seen.find((s) => s.path === "/kb/regression/cases" && s.opts?.method === "POST");
    expect(post?.opts?.body).toEqual({ unanswered_id: 1, expected_kind: "ask_back", expected_document_id: null });
  });

  it("409 REGRESSION_CASE_EXISTS ⇒ nói rõ, form vẫn mở", async () => {
    markError = new ApiError(409, "Conflict", JSON.stringify({ detail: { error: "REGRESSION_CASE_EXISTS", case_id: 9 } }));
    routeCalls();
    renderAt("/kb-admin?tab=unanswered");
    fireEvent.click(await screen.findByRole("button", { name: "Đánh dấu ca kiểm cho câu #1" }));
    fireEvent.click(await screen.findByRole("button", { name: "Lưu ca kiểm" }));
    expect(await screen.findByText("Câu này đã là ca kiểm.")).toBeTruthy();
    expect(screen.getByRole("dialog", { name: "Đánh dấu ca kiểm" })).toBeTruthy();
  });
});

describe("R-5 — lỗ hổng nội dung + mục con trên URL", () => {
  it("?view=gaps ⇒ cùng danh sách, group=content_gap cố định, không có ô lọc nhóm", async () => {
    const seen = routeCalls();
    renderAt("/kb-admin?tab=unanswered&view=gaps");
    await screen.findByRole("table", { name: /chưa trả lời được/ });
    expect(screen.getByRole("tab", { name: "Lỗ hổng nội dung" }).getAttribute("aria-selected")).toBe("true");
    expect(seen.some((s) => s.path.startsWith("/kb/unanswered?") && s.path.includes("group=content_gap"))).toBe(true);
    expect(screen.queryByLabelText("Nhóm nguyên nhân")).toBeNull();
    // Quản trị: ô Phòng ban thu hẹp danh mục.
    expect(screen.getByLabelText("Phòng ban")).toBeTruthy();
  });

  it("?view=regression ⇒ mục Ca kiểm hồi quy", async () => {
    routeCalls();
    renderAt("/kb-admin?tab=unanswered&view=regression");
    expect(await screen.findByText("Chưa có ca kiểm nào")).toBeTruthy();
  });
});
