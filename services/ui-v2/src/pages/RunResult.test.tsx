/**
 * AD-S5-4 (OQ-G3): một ca làm bị từ chối ở bước duyệt kết thúc `succeeded` với
 * `outcome = "rejected"`. Trang kết quả phải nói rõ "Bị từ chối duyệt" (ai, bước nào,
 * lý do) — không hiện "Hoàn thành" như một ca làm chạy hết.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/components/trust/TrustReconciliation", () => ({ TrustReconciliation: () => null }));
vi.mock("@/components/trust/TrustQuestions", () => ({ TrustQuestions: () => null }));
vi.mock("@/components/audit/AuditTimeline", () => ({ AuditTimeline: () => null }));
vi.mock("@/components/runs/RunSummaryCard", () => ({ RunSummaryCard: () => null }));
vi.mock("@/components/runs/RunLiveView", () => ({ RunLiveView: () => null }));
vi.mock("@/components/runs/useRunLive", () => ({
  useRunLive: () => ({ live: { result: null }, connection: "idle" }),
}));

import { RunResultPage } from "@/pages/RunResult";
import { api } from "@/lib/api";
import type { RunDetail } from "@/lib/types";

function detail(over: Partial<RunDetail>): RunDetail {
  return {
    run_id: "run_1", workflow_id: "wf_hr_12", workflow_name: "Tăng/giảm BHXH",
    status: "succeeded", started_at: new Date().toISOString(), finished_at: null,
    error: null, steps: [], artifacts: [], source_files: [], ...over,
  };
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/runs/run_1"]}>
        <Routes><Route path="/runs/:id" element={<RunResultPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("RunResultPage — outcome", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("says the run was rejected, by whom, at which step and why", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(detail({
      outcome: "rejected",
      outcome_detail: { approval_id: "appr_1", step_id: "s04_approval",
                        decided_by: "hr.approver", reason: "Thiếu chứng từ", decided_at: null },
    }));
    renderPage();
    expect(await screen.findByText("Bị từ chối duyệt")).toBeTruthy();
    const note = screen.getByRole("status");
    for (const part of ["hr.approver", "s04_approval", "Thiếu chứng từ"]) {
      expect(note.textContent).toContain(part);
    }
  });

  it("shows no rejection note for a completed run", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(detail({ outcome: "completed" }));
    renderPage();
    await screen.findByText("Tăng/giảm BHXH");
    expect(screen.queryByText("Bị từ chối duyệt")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });
});
