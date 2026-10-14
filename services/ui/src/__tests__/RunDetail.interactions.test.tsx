/**
 * RunDetail interaction coverage — src/pages-next/RunDetail.tsx.
 *
 * The existing RunDetail.failure / RunDetail.diagram suites cover the failure
 * banner + stepless/diagram branches. This suite EXERCISES the remaining
 * page-level handlers that those don't reach:
 *   - running run → "Cancel" button → cancelMutation → api.cancelRun + toast
 *   - terminal success → "Rerun all" CTA → navigate(/templates/:id/run, prefill)
 *   - inline final-report ("Kết quả") rendering from run.outputs
 *   - audit summary list + audit link
 *   - pending-approvals card → opens ApprovalDetailSheet → approve via
 *     decideMutation (category + note) → api.decide + toast
 *   - validation-blocked approve (no category/note) → decide NOT called
 *
 * Uses the `vi` locale to match the sibling RunDetail tests (some run.* keys only
 * carry curated vi translations). SSE is stubbed so useAgentWork opens no channel.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import viMessages from "@/i18n/vi.json";

// ─── Mocks ───────────────────────────────────────────────────────────────────

vi.mock("@/lib/sse", () => ({ connectSSE: () => () => {} }));

const toastSuccess = vi.fn();
const toastError = vi.fn();
const toastInfo = vi.fn();
vi.mock("sonner", () => ({
  toast: {
    success: (...a: unknown[]) => toastSuccess(...a),
    error: (...a: unknown[]) => toastError(...a),
    info: (...a: unknown[]) => toastInfo(...a),
  },
}));

const getRunSpy = vi.fn();
const getAgentWorkSpy = vi.fn();
const cancelRunSpy = vi.fn();
const rerunAgentSpy = vi.fn();
const decideSpy = vi.fn();

vi.mock("@/lib/api", () => ({
  api: {
    getRun: (id: string) => getRunSpy(id),
    getAgentWork: (id: string) => getAgentWorkSpy(id),
    cancelRun: (id: string) => cancelRunSpy(id),
    rerunAgent: (runId: string, agentId: string, reason: string) =>
      rerunAgentSpy(runId, agentId, reason),
    decide: (id: string, status: string, payload: unknown) => decideSpy(id, status, payload),
  },
}));

import RunDetailV2 from "@/pages-next/RunDetail";

// ─── Fixtures ─────────────────────────────────────────────────────────────────

function LocationProbe() {
  const loc = useLocation();
  return (
    <>
      <div data-testid="loc-display">{loc.pathname}</div>
      <div data-testid="loc-state">{JSON.stringify(loc.state ?? {})}</div>
    </>
  );
}

function agentWork(overrides: Record<string, unknown> = {}) {
  return {
    run_id: "run_1",
    workflow: { id: "finance.tax_reconciliation.v2", display_name: "Đối soát thuế", version: "1.0.0" },
    status: "succeeded",
    phases: [],
    nodes: [],
    edges: [],
    handoffs: [],
    domains: [],
    trust_signals: null,
    ...overrides,
  };
}

/** A single node + its single-phase swimlane (mirrors the real BE `_build_phases`
 *  shape so NeonAgentWorkDAG renders a clickable node). */
function workWithNode(status: string, over: Record<string, unknown> = {}) {
  const n = {
    task_id: "a",
    agent_id: "agent_a",
    display_name: "An Quang",
    kind: "data_transform",
    capability: "transform.x",
    capability_label_vi: "Chuẩn hoá",
    status,
    started_at: "2026-06-09T01:01:00+00:00",
    ...over,
  };
  return agentWork({
    status: "failed",
    phases: [{ id: "all", label_key: "run.phase.all", label_vi: "Toàn bộ", agent_ids: ["agent_a"] }],
    nodes: [n],
    edges: [],
  });
}

function run(overrides: Record<string, unknown> = {}) {
  return {
    run_id: "run_1",
    workflow_id: "finance.tax_reconciliation.v2",
    workflow_version: "1.0.0",
    status: "succeeded",
    started_at: "2026-06-09T01:00:00+00:00",
    finished_at: "2026-06-09T01:05:00+00:00",
    inputs: {},
    ...overrides,
  };
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
        <MemoryRouter initialEntries={["/runs/run_1"]}>
          <LocationProbe />
          <Routes>
            <Route path="/runs/:id" element={<RunDetailV2 />} />
            <Route path="/workflows/:id/run" element={<div data-testid="page-run-new" />} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  getRunSpy.mockReset();
  getAgentWorkSpy.mockReset();
  cancelRunSpy.mockReset();
  rerunAgentSpy.mockReset();
  decideSpy.mockReset();
  toastSuccess.mockReset();
  toastError.mockReset();
  toastInfo.mockReset();
});

// ─── Header + status ────────────────────────────────────────────────────────────

describe("RunDetail — header & status", () => {
  it("renders the workflow display name + status pill from the agent-work response", async () => {
    getRunSpy.mockResolvedValue(run());
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "succeeded" }));
    renderPage();

    expect(await screen.findByTestId("run-header-title")).toHaveTextContent("Đối soát thuế");
    expect(screen.getByTestId("run-status-pill")).toBeInTheDocument();
    // run id surfaced in the header
    expect(screen.getByText("run_1")).toBeInTheDocument();
  });

  it("surfaces the cross-domain chips when the work response carries domains", async () => {
    getRunSpy.mockResolvedValue(run());
    getAgentWorkSpy.mockResolvedValue(agentWork({ domains: ["finance", "legal"] }));
    renderPage();

    expect(await screen.findByTestId("run-header-domains")).toBeInTheDocument();
    expect(screen.getByTestId("run-domain-chip-finance")).toHaveTextContent("finance");
    expect(screen.getByTestId("run-domain-chip-legal")).toHaveTextContent("legal");
  });

  it("renders the error state with a retry when the run query fails", async () => {
    getRunSpy.mockRejectedValue(new Error("load-failed-xyz"));
    getAgentWorkSpy.mockResolvedValue(agentWork());
    renderPage();

    expect(await screen.findByText(/load-failed-xyz/i)).toBeInTheDocument();
    // retry button present (re-fetches both queries)
    const retry = screen.getByRole("button", { name: /thử lại|retry|tải lại/i });
    getRunSpy.mockResolvedValue(run());
    fireEvent.click(retry);
    await waitFor(() => expect(getRunSpy).toHaveBeenCalledTimes(2));
  });
});

// ─── Cancel (non-terminal run) ──────────────────────────────────────────────────

describe("RunDetail — cancel", () => {
  it("a running run shows Cancel (not Rerun-all) and cancel calls api.cancelRun + success toast", async () => {
    getRunSpy.mockResolvedValue(run({ status: "running", finished_at: undefined }));
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "running" }));
    cancelRunSpy.mockResolvedValue({ status: "cancelled", run_id: "run_1" });
    renderPage();

    await screen.findByTestId("run-status-pill");
    // running → no rerun-all CTA
    expect(screen.queryByTestId("run-rerun-all")).not.toBeInTheDocument();

    const cancelBtn = screen.getByRole("button", { name: /Huỷ|Hủy|dừng|cancel/i });
    fireEvent.click(cancelBtn);
    await waitFor(() => expect(cancelRunSpy).toHaveBeenCalledWith("run_1"));
    await waitFor(() => expect(toastSuccess).toHaveBeenCalled());
  });

  it("a failing cancel surfaces an error toast", async () => {
    getRunSpy.mockResolvedValue(run({ status: "running", finished_at: undefined }));
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "running" }));
    cancelRunSpy.mockRejectedValue(new Error("cannot-cancel"));
    renderPage();

    await screen.findByTestId("run-status-pill");
    fireEvent.click(screen.getByRole("button", { name: /Huỷ|Hủy|dừng|cancel/i }));
    await waitFor(() => expect(toastError).toHaveBeenCalled());
  });
});

// ─── Rerun-all CTA (terminal run) ────────────────────────────────────────────────

describe("RunDetail — rerun all", () => {
  it("a terminal run shows Rerun-all which navigates to RunNew prefilled with run.inputs", async () => {
    getRunSpy.mockResolvedValue(run({ status: "succeeded", inputs: { period: "2026-05" } }));
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "succeeded" }));
    renderPage();

    const rerunAll = await screen.findByTestId("run-rerun-all");
    fireEvent.click(rerunAll);
    await waitFor(() =>
      expect(screen.getByTestId("loc-display")).toHaveTextContent(
        "/workflows/finance.tax_reconciliation.v2/run",
      ),
    );
    expect(screen.getByTestId("loc-state")).toHaveTextContent("2026-05");
  });
});

// ─── Inline final report (run.outputs) ───────────────────────────────────────────

describe("RunDetail — inline result", () => {
  it("renders the inline result table when run.outputs carries a report artifact", async () => {
    getRunSpy.mockResolvedValue(
      run({
        status: "succeeded",
        outputs: {
          report_step: {
            report: {
              columns: ["invoice", "amount"],
              frame: [
                { invoice: "INV-1", amount: 100 },
                { invoice: "INV-2", amount: 200 },
              ],
              filename: "reconciliation.xlsx",
              row_count: 2,
            },
          },
        },
      }),
    );
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "succeeded" }));
    renderPage();

    expect(await screen.findByTestId("run-result-section")).toBeInTheDocument();
    expect(screen.getByTestId("run-result-filename")).toHaveTextContent("reconciliation.xlsx");
    expect(screen.getByTestId("run-result-table")).toBeInTheDocument();
    expect(screen.getByText("INV-1")).toBeInTheDocument();
    expect(screen.getByText("INV-2")).toBeInTheDocument();
  });

  it("renders no result section when outputs carry no report-shaped value", async () => {
    getRunSpy.mockResolvedValue(run({ status: "succeeded", outputs: { s: { rows: [1, 2, 3] } } }));
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "succeeded" }));
    renderPage();

    await screen.findByTestId("run-status-pill");
    expect(screen.queryByTestId("run-result-section")).not.toBeInTheDocument();
  });
});

// ─── Audit summary ───────────────────────────────────────────────────────────────

describe("RunDetail — audit", () => {
  it("renders the (capped) audit list with event types + actor and an audit link", async () => {
    getRunSpy.mockResolvedValue(
      run({
        status: "succeeded",
        audit: [
          { id: 1, event_type: "run.started", actor: "vendor.01", created_at: "2026-06-09T01:00:00+00:00" },
          { id: 2, event_type: "run.succeeded", actor: "system", created_at: "2026-06-09T01:05:00+00:00", display_name_at_decision: "An Tin" },
        ],
      }),
    );
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "succeeded" }));
    renderPage();

    await screen.findByTestId("run-status-pill");
    expect(screen.getByText("run.started")).toBeInTheDocument();
    expect(screen.getByText("run.succeeded")).toBeInTheDocument();
    expect(screen.getByText(/vendor\.01/)).toBeInTheDocument();
    expect(screen.getByText(/An Tin/)).toBeInTheDocument();
    // audit link points at the run's audit sub-route
    const auditLinks = screen.getAllByRole("link").filter((a) => a.getAttribute("href") === "/runs/run_1/audit");
    expect(auditLinks.length).toBeGreaterThanOrEqual(1);
  });

  it("renders no audit card when there are no audit events", async () => {
    getRunSpy.mockResolvedValue(run({ status: "succeeded", audit: [] }));
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "succeeded" }));
    renderPage();
    await screen.findByTestId("run-status-pill");
    expect(screen.queryByRole("link", { name: /\/runs\/run_1\/audit/ })).not.toBeInTheDocument();
  });
});

// ─── Pending approvals → ApprovalDetailSheet → decide ────────────────────────────

describe("RunDetail — pending approvals", () => {
  function runWithApproval() {
    return run({
      status: "awaiting_approval",
      finished_at: undefined,
      approvals: [
        {
          approval_id: "appr_1",
          step_id: "human_review",
          status: "pending",
          approver_role: "finance.manager",
          payload: { title: "Duyệt báo cáo", summary: "Đối soát xong" },
        },
      ],
    });
  }

  it("clicking a pending approval card opens the detail sheet", async () => {
    getRunSpy.mockResolvedValue(runWithApproval());
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "awaiting_approval" }));
    renderPage();

    await screen.findByTestId("run-status-pill");
    // the pending-approval card title (run.approval.title with step interpolation)
    const card = await screen.findByText(/human_review/i);
    fireEvent.click(card);

    // The approval sheet opens (its reason form + approve/reject controls appear).
    expect(await screen.findByLabelText(/lý do|reason/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /duyệt|approve/i })).toBeInTheDocument();
  });

  it("approving without a category/note shows validation and does NOT call api.decide", async () => {
    getRunSpy.mockResolvedValue(runWithApproval());
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "awaiting_approval" }));
    renderPage();

    await screen.findByTestId("run-status-pill");
    fireEvent.click(await screen.findByText(/human_review/i));

    const approve = await screen.findByRole("button", { name: /duyệt|approve/i });
    fireEvent.click(approve);
    // Blocked by validation → decide must not fire.
    await waitFor(() => expect(decideSpy).not.toHaveBeenCalled());
  });

  it("a complete approve (category + note ≥10 chars) calls api.decide('approved') + success toast", async () => {
    getRunSpy.mockResolvedValue(runWithApproval());
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "awaiting_approval" }));
    decideSpy.mockResolvedValue({ ok: true });
    renderPage();

    await screen.findByTestId("run-status-pill");
    fireEvent.click(await screen.findByText(/human_review/i));

    // Pick a reason category via the Radix Select.
    const trigger = await screen.findByLabelText(/lý do|reason/i);
    fireEvent.click(trigger);
    // Options are rendered in a Radix listbox; choose the first concrete option.
    const option = await screen.findByRole("option", { name: /^Tuân thủ$/i });
    fireEvent.click(option);

    // Fill the note (≥ 10 chars).
    const note = document.getElementById("approval-reason-note") as HTMLTextAreaElement;
    fireEvent.change(note, { target: { value: "Đã kiểm tra kỹ kết quả đối soát." } });

    fireEvent.click(screen.getByRole("button", { name: /duyệt|approve/i }));
    await waitFor(() => expect(decideSpy).toHaveBeenCalled());
    expect(decideSpy.mock.calls[0][0]).toBe("appr_1");
    expect(decideSpy.mock.calls[0][1]).toBe("approved");
    await waitFor(() => expect(toastSuccess).toHaveBeenCalled());
  });

  it("a complete reject calls api.decide('rejected')", async () => {
    getRunSpy.mockResolvedValue(runWithApproval());
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "awaiting_approval" }));
    decideSpy.mockResolvedValue({ ok: true });
    renderPage();

    await screen.findByTestId("run-status-pill");
    fireEvent.click(await screen.findByText(/human_review/i));

    const trigger = await screen.findByLabelText(/lý do|reason/i);
    fireEvent.click(trigger);
    fireEvent.click(await screen.findByRole("option", { name: /^Tuân thủ$/i }));

    const note = document.getElementById("approval-reason-note") as HTMLTextAreaElement;
    fireEvent.change(note, { target: { value: "Số liệu chưa khớp, cần làm lại." } });

    fireEvent.click(screen.getByRole("button", { name: /từ chối|reject/i }));
    await waitFor(() => expect(decideSpy).toHaveBeenCalled());
    expect(decideSpy.mock.calls[0][1]).toBe("rejected");
  });
});

// ─── Per-agent rerun (node → AgentDetailPanel → RerunAgentModal → decide) ─────────

describe("RunDetail — rerun a single agent", () => {
  it("selecting a failed node opens the detail panel; rerun submits api.rerunAgent + success toast", async () => {
    getRunSpy.mockResolvedValue(run({ status: "failed", error: "ValueError: boom" }));
    getAgentWorkSpy.mockResolvedValue(workWithNode("failed", { error: "ValueError: boom" }));
    rerunAgentSpy.mockResolvedValue({ status: "queued" });
    renderPage();

    // Click the planned node → AgentDetailPanel opens.
    fireEvent.click(await screen.findByTestId("neon-agent-a"));
    expect(await screen.findByTestId("agent-detail-panel")).toBeInTheDocument();

    // Open the rerun modal from the panel.
    fireEvent.click(screen.getByTestId("rerun-agent-btn"));
    const reasonInput = await screen.findByTestId("rerun-reason-input");

    // Confirm is disabled until a ≥3-char reason is entered.
    expect(screen.getByTestId("rerun-confirm-btn")).toBeDisabled();
    fireEvent.change(reasonInput, { target: { value: "thử lại sau khi sửa cột" } });
    expect(screen.getByTestId("rerun-confirm-btn")).not.toBeDisabled();

    fireEvent.click(screen.getByTestId("rerun-confirm-btn"));
    await waitFor(() =>
      expect(rerunAgentSpy).toHaveBeenCalledWith("run_1", "agent_a", "thử lại sau khi sửa cột"),
    );
    await waitFor(() => expect(toastSuccess).toHaveBeenCalled());
  });

  it("rerun returning feature_disabled shows an info toast (no success)", async () => {
    getRunSpy.mockResolvedValue(run({ status: "failed", error: "x" }));
    getAgentWorkSpy.mockResolvedValue(workWithNode("failed", { error: "x" }));
    rerunAgentSpy.mockResolvedValue({ status: "feature_disabled", message: "Tính năng đang tắt" });
    renderPage();

    fireEvent.click(await screen.findByTestId("neon-agent-a"));
    fireEvent.click(await screen.findByTestId("rerun-agent-btn"));
    fireEvent.change(await screen.findByTestId("rerun-reason-input"), {
      target: { value: "cần chạy lại lần nữa" },
    });
    fireEvent.click(screen.getByTestId("rerun-confirm-btn"));

    await waitFor(() => expect(toastInfo).toHaveBeenCalledWith("Tính năng đang tắt"));
    expect(toastSuccess).not.toHaveBeenCalled();
  });

  it("a failing rerun surfaces an error toast", async () => {
    getRunSpy.mockResolvedValue(run({ status: "failed", error: "x" }));
    getAgentWorkSpy.mockResolvedValue(workWithNode("failed", { error: "x" }));
    rerunAgentSpy.mockRejectedValue(new Error("rerun-blew-up"));
    renderPage();

    fireEvent.click(await screen.findByTestId("neon-agent-a"));
    fireEvent.click(await screen.findByTestId("rerun-agent-btn"));
    fireEvent.change(await screen.findByTestId("rerun-reason-input"), {
      target: { value: "chạy lại đi" },
    });
    fireEvent.click(screen.getByTestId("rerun-confirm-btn"));

    await waitFor(() => expect(toastError).toHaveBeenCalled());
  });
});
