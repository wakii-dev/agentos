/**
 * Mục "Ca kiểm hồi quy" (spec kb-learning-loop R-3): bộ ca (sửa kỳ vọng = PATCH, gỡ = DELETE
 * sau xác nhận), các lần chạy, "Chạy ngay" (POST; 409 nói rõ), báo cáo theo nhóm + so lần trước.
 * Mock ở biên `lib/http.call`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RegressionPanel } from "@/components/kb/RegressionPanel";
import { ApiError, call } from "@/lib/http";
import type { KbRegressionCase, KbRegressionRun } from "@/lib/kbLearningTypes";

vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: vi.fn() };
});

const CASE: KbRegressionCase = {
  id: 5, question_redacted: "nghỉ phép năm mấy ngày", expected_kind: "answer_from_document",
  expected_document_id: 7, expected_document_title: "Quy chế nghỉ phép", source_unanswered_id: 1,
  source_group: "verifier_reject", category_id: 11, status: "active", created_by: "kb.admin",
  created_at: "2026-10-29T01:00:00Z", updated_at: "2026-10-29T01:00:00Z", retired_by: null, retired_at: null,
};
const RUN: KbRegressionRun = {
  id: 3, trigger: "nightly", day: "2026-10-29", status: "completed", case_cap: 300, case_count: 2,
  passed: 1, failed: 1, errored: 0, pass_rate: 0.5, stop_reason: null, requested_by: "schedule",
  created_at: "2026-10-29T18:00:00Z", started_at: "2026-10-29T18:00:01Z", finished_at: "2026-10-29T18:05:00Z",
};
const REPORT = {
  run: RUN, pass_rate: 0.5, previous_run_id: 2,
  groups: { verifier_reject: { total: 2, passed: 1, pass_rate: 0.5 } },
  delta: { pass_rate: 0.5, previous_pass_rate: 0, turned_green: [5], turned_red: [], compared_cases: 2,
    groups: { verifier_reject: { pass_rate: 0.5, previous_pass_rate: 0 } } },
  results: [{ case_id: 5, question_redacted: "nghỉ phép năm mấy ngày", expected_kind: "answer_from_document",
    expected_document_id: 7, outcome: "pass", passed: true, verdict: "answered", tier: "T2",
    cited_document_ids: [7], reason: "answered", diagnosis_group: "verifier_reject", latency_ms: 2100 }],
};

let runNowError: unknown = null;
function routeCalls() {
  const seen: { path: string; opts?: { method?: string; body?: unknown } }[] = [];
  vi.mocked(call).mockImplementation(async (path: string, opts?: { method?: string; body?: unknown }) => {
    seen.push({ path, opts });
    const method = opts?.method ?? "GET";
    if (path.startsWith("/kb/unanswered/groups")) {
      return { days: 14, since: "2026-10-16", until: "2026-10-29", version: "v", totals: {}, counts: [],
        groups: [{ code: "verifier_reject", label: "Bộ kiểm chứng bác câu trả lời" }] } as never;
    }
    if (path.startsWith("/kb/regression/cases?")) return { cases: [CASE], has_more: false, next_cursor: null } as never;
    if (path === "/kb/regression/cases/5") return { case: { ...CASE, status: method === "DELETE" ? "retired" : "active" } } as never;
    if (path.startsWith("/kb/regression/runs?")) return { runs: [RUN] } as never;
    if (path === "/kb/regression/runs" && method === "POST") {
      if (runNowError) throw runNowError;
      return { run: { ...RUN, id: 4, status: "queued" }, workflow_id: "w" } as never;
    }
    if (path === "/kb/regression/runs/3") return REPORT as never;
    if (path.startsWith("/kb/documents")) return { documents: [], count: 0, total: 0, limit: 20, offset: 0 } as never;
    throw new Error(`đường dẫn không mong đợi: ${path}`);
  });
  return seen;
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><RegressionPanel /></QueryClientProvider>);
}

beforeEach(() => { vi.clearAllMocks(); runNowError = null; });

describe("bộ ca kiểm", () => {
  it("hiện kỳ vọng + văn bản + nhóm gốc (nhãn từ API)", async () => {
    routeCalls();
    renderPanel();
    const table = await screen.findByRole("table", { name: "Bộ ca kiểm hồi quy" });
    expect(within(table).getByText("Trả lời từ văn bản")).toBeTruthy();
    expect(within(table).getByText(/Quy chế nghỉ phép · #7/)).toBeTruthy();
    expect(await within(table).findByText("Bộ kiểm chứng bác câu trả lời")).toBeTruthy();
  });

  it("sửa kỳ vọng ⇒ PATCH; chuyển sang 'từ chối đúng' thì bỏ văn bản", async () => {
    const seen = routeCalls();
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Sửa kỳ vọng ca #5" }));
    const dialog = await screen.findByRole("dialog", { name: "Sửa kỳ vọng ca #5" });
    fireEvent.click(within(dialog).getByLabelText(/Từ chối đúng/));
    fireEvent.click(within(dialog).getByRole("button", { name: "Lưu kỳ vọng" }));
    await waitFor(() => expect(seen.some((s) => s.opts?.method === "PATCH")).toBe(true));
    expect(seen.find((s) => s.opts?.method === "PATCH")?.opts?.body)
      .toEqual({ expected_kind: "refuse_correctly", expected_document_id: null });
  });

  it("gỡ khỏi bộ cần xác nhận ⇒ DELETE", async () => {
    const seen = routeCalls();
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Gỡ ca #5 khỏi bộ" }));
    expect(seen.some((s) => s.opts?.method === "DELETE")).toBe(false);
    const dialog = await screen.findByRole("dialog", { name: "Gỡ ca #5 khỏi bộ?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Gỡ khỏi bộ" }));
    await waitFor(() => expect(seen.some((s) => s.path === "/kb/regression/cases/5" && s.opts?.method === "DELETE")).toBe(true));
  });
});

describe("lần chạy", () => {
  it("Chạy ngay ⇒ POST; 409 ⇒ câu giải thích", async () => {
    runNowError = new ApiError(409, "Conflict", JSON.stringify({ detail: { error: "REGRESSION_RUN_ACTIVE", run_id: 4 } }));
    const seen = routeCalls();
    renderPanel();
    await screen.findByRole("table", { name: /Các lần chạy lại/ });
    fireEvent.click(screen.getByRole("button", { name: "Chạy ngay" }));
    expect(await screen.findByText(/Đang có một lần chạy chờ hoặc đang chạy/)).toBeTruthy();
    expect(seen.some((s) => s.path === "/kb/regression/runs" && s.opts?.method === "POST")).toBe(true);
  });

  it("báo cáo: tỉ lệ theo nhóm + so lần trước (chuyển xanh)", async () => {
    routeCalls();
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Xem báo cáo lần chạy #3" }));
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo lần chạy #3" });
    expect(await within(dialog).findByText(/So với lần #2/)).toBeTruthy();
    expect(within(dialog).getByText("Chuyển xanh (1)")).toBeTruthy();
    const byGroup = within(dialog).getByRole("table", { name: "Tỉ lệ đạt theo nhóm nguyên nhân" });
    expect(within(byGroup).getByText("1 / 2")).toBeTruthy();
    expect(within(dialog).getByText("Đã trả lời đúng văn bản · trích văn bản #7")).toBeTruthy();
  });
});
