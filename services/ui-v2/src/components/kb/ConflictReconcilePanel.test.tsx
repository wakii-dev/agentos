/**
 * Xét lại cờ mâu thuẫn (spec kb-learning-loop R-4): kế hoạch mới nhất hiện số theo lý do;
 * "Áp dụng" phải qua hộp xác nhận (HITL); kế hoạch cũ không áp được; 409 STALE ⇒ câu giải
 * thích + tải lại kế hoạch. Mock ở biên `lib/http.call`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ConflictReconcilePanel } from "@/components/kb/ConflictReconcilePanel";
import { ApiError, call } from "@/lib/http";
import type { KbReconcilePlan } from "@/lib/kbLearningTypes";

vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: vi.fn() };
});

const counts = { open_fact_conflicts: 3, fake: 2, real_left_open: 1, closed: 2, restored_facts: 2, rolled_back: 0, failed: 0 };
const plan = (over: Partial<KbReconcilePlan> = {}): KbReconcilePlan => ({
  plan_id: 8, created_at: "2026-10-29T02:00:00Z", outcome: "ok", trigger: "schedule", actor: "schedule",
  current_rules_version: "v1+abc", rules_version: "v1+abc", gate_version: "v1", mode: "dry_run",
  stale: false, applied: null, counts, outcomes: { closed: 2 },
  by_fake_reason: { different_subject: 1, junk_attribute: 1 }, skipped: { document_not_live: 1 },
  conflict_ids: [101, 102], real_conflict_ids: [103], items: [], items_truncated: false, ...over,
});

let current: KbReconcilePlan | null = plan();
let applyError: unknown = null;
function routeCalls() {
  const seen: { path: string; method: string }[] = [];
  vi.mocked(call).mockImplementation(async (path: string, opts?: { method?: string }) => {
    const method = opts?.method ?? "GET";
    seen.push({ path, method });
    if (path === "/kb/conflicts/reconcile") return { plan: current, current_rules_version: "v1+abc" } as never;
    if (path === "/kb/conflicts/reconcile/plan") return { plan: plan({ plan_id: 9, trigger: "manual", actor: "kb.admin" }) } as never;
    if (path === "/kb/conflicts/reconcile/8/apply") {
      if (applyError) throw applyError;
      return { result: { ...plan(), mode: "apply", plan_id: 8, apply_id: 10, already_applied: false } } as never;
    }
    throw new Error(`đường dẫn không mong đợi: ${path}`);
  });
  return seen;
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ConflictReconcilePanel /></QueryClientProvider>);
}

beforeEach(() => { vi.clearAllMocks(); current = plan(); applyError = null; });

describe("R-4 — xét lại cờ", () => {
  it("hiện số theo lý do + mẫu id", async () => {
    routeCalls();
    renderPanel();
    expect(await screen.findByText(/Kế hoạch #8/)).toBeTruthy();
    expect(screen.getByText(/Khác đối tượng/)).toBeTruthy();
    expect(screen.getByText(/Văn bản không còn hiệu lực/)).toBeTruthy();
    expect(screen.getByText(/#101, #102/)).toBeTruthy();
  });

  it("Áp dụng qua hộp xác nhận ⇒ POST apply + báo kết quả", async () => {
    const seen = routeCalls();
    renderPanel();
    await screen.findByText(/Kế hoạch #8/);
    fireEvent.click(screen.getByRole("button", { name: "Áp dụng" }));
    expect(seen.some((s) => s.path.endsWith("/apply"))).toBe(false);
    const dialog = await screen.findByRole("dialog", { name: "Áp dụng kế hoạch #8?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Xác nhận áp dụng" }));
    expect(await screen.findByText("Đã đóng 2 cờ giả, khôi phục 2 dữ kiện.")).toBeTruthy();
    expect(seen.some((s) => s.path === "/kb/conflicts/reconcile/8/apply" && s.method === "POST")).toBe(true);
  });

  it("kế hoạch đã cũ ⇒ không áp dụng được", async () => {
    current = plan({ stale: true });
    routeCalls();
    renderPanel();
    expect(await screen.findByText("Đã cũ — lập lại")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Áp dụng" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("409 RECONCILE_PLAN_STALE ⇒ câu giải thích + tải lại kế hoạch", async () => {
    applyError = new ApiError(409, "Conflict", JSON.stringify({ detail: { error: "RECONCILE_PLAN_STALE", plan_id: 8 } }));
    const seen = routeCalls();
    renderPanel();
    await screen.findByText(/Kế hoạch #8/);
    fireEvent.click(screen.getByRole("button", { name: "Áp dụng" }));
    fireEvent.click(await screen.findByRole("button", { name: "Xác nhận áp dụng" }));
    expect(await screen.findByText(/Kế hoạch đã cũ/)).toBeTruthy();
    await waitFor(() => expect(seen.filter((s) => s.path === "/kb/conflicts/reconcile").length).toBeGreaterThan(1));
  });

  it("Lập kế hoạch lại ⇒ POST plan và hiện kế hoạch mới", async () => {
    current = null;
    routeCalls();
    renderPanel();
    expect(await screen.findByText(/Chưa có kế hoạch nào/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Lập kế hoạch lại" }));
    expect(await screen.findByText(/Kế hoạch #9/)).toBeTruthy();
  });
});
