/**
 * RunDetail run-diagram tests — R-3 (spec spec-and-run-fixes-2026-06-09, R2).
 *
 * The R2 BE contract makes GET /runs/:id/agent-work emit EVERY planned node of
 * the workflow definition (status `pending` until an invocation exists), so the
 * run page must:
 *   (AC-3.1) render the orchestration diagram whenever nodes are present —
 *            NOT the `run.dag.empty` placeholder — with each node carrying its
 *            own live status color.
 *   (AC-3.2) show a diagnostic banner when a *terminal* run executed zero steps
 *            (all planned nodes still `pending` — a legacy stepless workflow),
 *            instead of a misleading blank or falsely-green success.
 *
 * xyflow needs ResizeObserver (polyfilled in setup.ts) + ReactFlowProvider
 * (provided by NeonAgentWorkDAG itself).
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import viMessages from "@/i18n/vi.json";

// SSE is irrelevant here; stub it so useAgentWork doesn't open a channel.
vi.mock("@/lib/sse", () => ({ connectSSE: () => () => {} }));

const getRunSpy = vi.fn();
const getAgentWorkSpy = vi.fn();

vi.mock("@/lib/api", () => ({
  api: {
    getRun: (id: string) => getRunSpy(id),
    getAgentWork: (id: string) => getAgentWorkSpy(id),
    cancelRun: vi.fn(),
    rerunAgent: vi.fn(),
    decide: vi.fn(),
  },
}));

import RunDetailV2 from "@/pages-next/RunDetail";

interface NodeOverride {
  task_id: string;
  agent_id: string;
  display_name: string;
  status: string;
}

function node(o: NodeOverride) {
  return {
    kind: "data_transform",
    capability: "transform.x",
    capability_label_vi: "Chuẩn hoá",
    ...o,
  };
}

// The real BE (`_build_phases`) always returns at least one phase — the single
// "all" bucket whose agent_ids span every node — so the diagram always has a
// swimlane to render planned nodes into. Mirror that shape: derive the phase
// from the nodes a test declares.
function phasesFor(nodes: { agent_id: string }[]) {
  return [{ id: "all", label_key: "run.phase.all", label_vi: "Toàn bộ", agent_ids: nodes.map((n) => n.agent_id) }];
}

function agentWork(overrides: Record<string, unknown> = {}) {
  const nodes = (overrides.nodes as { agent_id: string }[] | undefined) ?? [];
  return {
    run_id: "run_1",
    workflow: { id: "finance.tax_reconciliation.v2", display_name: "Đối soát thuế", version: "1.0.0" },
    status: "succeeded",
    phases: phasesFor(nodes),
    nodes: [],
    edges: [],
    handoffs: [],
    domains: [],
    trust_signals: null,
    ...overrides,
  };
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
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
        <MemoryRouter initialEntries={["/runs/run_1"]}>
          <Routes>
            <Route path="/runs/:id" element={<RunDetailV2 />} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

describe("RunDetail run diagram (R-3 / R2)", () => {
  beforeEach(() => {
    getRunSpy.mockReset();
    getAgentWorkSpy.mockReset();
  });

  it("AC-3.1 — renders the diagram (not the empty state) with per-node status from the planned graph", async () => {
    getRunSpy.mockResolvedValue(run());
    getAgentWorkSpy.mockResolvedValue(
      agentWork({
        nodes: [
          node({ task_id: "a", agent_id: "agent_a", display_name: "An Quang", status: "succeeded" }),
          node({ task_id: "b", agent_id: "agent_b", display_name: "An Thu", status: "pending" }),
        ],
        edges: [{ from: "a", to: "b", type: "control" }],
      }),
    );

    renderPage();

    // The Neon diagram canvas renders — proving we did NOT fall into run.dag.empty.
    const dag = await screen.findByTestId("neon-agent-work-dag");
    expect(dag).toBeInTheDocument();

    // The genuine empty placeholder must be absent.
    expect(screen.queryByText("Chưa có đồng đội nào được phân công.")).not.toBeInTheDocument();

    // Each planned node carries its own status color via statusVisual (data-status).
    expect(screen.getByTestId("neon-agent-a")).toHaveAttribute("data-status", "succeeded");
    expect(screen.getByTestId("neon-agent-b")).toHaveAttribute("data-status", "pending");

    // A succeeded run with at least one started node is NOT a stepless run.
    expect(screen.queryByTestId("run-stepless-banner")).not.toBeInTheDocument();
  });

  it("AC-3.2 — terminal run with zero executed steps shows the diagnostic banner + recreate-team CTA", async () => {
    getRunSpy.mockResolvedValue(run({ status: "succeeded" }));
    getAgentWorkSpy.mockResolvedValue(
      agentWork({
        status: "succeeded",
        // Planned graph resolved from the definition, but NO invocation ever
        // ran → every node still `pending` (and never `started_at`) at a
        // terminal run state.
        nodes: [
          node({ task_id: "a", agent_id: "agent_a", display_name: "An Quang", status: "pending" }),
          node({ task_id: "b", agent_id: "agent_b", display_name: "An Thu", status: "pending" }),
        ],
        edges: [{ from: "a", to: "b", type: "control" }],
      }),
    );

    renderPage();

    const banner = await screen.findByTestId("run-stepless-banner");
    expect(banner).toBeInTheDocument();
    expect(banner).toHaveTextContent(
      "Quy trình này không có bước chạy được — hãy tạo lại đội để sinh đặc tả.",
    );
    // R-4 — the legitimately-stepless banner now carries an actionable CTA.
    expect(screen.getByTestId("run-stepless-cta-recreate-team")).toBeInTheDocument();

    // The (all-pending) planned diagram still renders alongside the banner —
    // not the misleading empty placeholder, not a falsely-green-only view.
    expect(screen.getByTestId("neon-agent-work-dag")).toBeInTheDocument();
    expect(screen.queryByText("Chưa có đồng đội nào được phân công.")).not.toBeInTheDocument();
  });

  it("R-4 — a failed + NOT_RUNNABLE run with all-pending planned nodes shows EXACTLY ONE banner (stepless), not a duplicate recreate-team CTA", async () => {
    // The R2 BE contract emits every planned node even when the workflow has no
    // runnable steps, so a NOT_RUNNABLE run CAN carry all-pending nodes (not just
    // nodes:[]). Previously this tripped BOTH the red failure banner
    // (category='not_runnable') AND the yellow stepless banner, rendering the
    // "Tạo lại đội" CTA twice. The failure banner is now gated on !isSteplessRun
    // so the stepless banner (the more specific NOT_RUNNABLE surface) wins alone.
    getRunSpy.mockResolvedValue(
      run({
        status: "failed",
        finished_at: "2026-06-09T01:00:10+00:00",
        error: "NOT_RUNNABLE: workflow has no runnable steps",
      }),
    );
    getAgentWorkSpy.mockResolvedValue(
      agentWork({
        status: "failed",
        nodes: [
          node({ task_id: "a", agent_id: "agent_a", display_name: "An Quang", status: "pending" }),
          node({ task_id: "b", agent_id: "agent_b", display_name: "An Thu", status: "pending" }),
        ],
        edges: [{ from: "a", to: "b", type: "control" }],
      }),
    );

    renderPage();

    // The stepless banner is the single surface — with exactly one recreate CTA.
    expect(await screen.findByTestId("run-stepless-banner")).toBeInTheDocument();
    expect(screen.getByTestId("run-stepless-cta-recreate-team")).toBeInTheDocument();
    // The red failure banner stands down (would otherwise duplicate the CTA).
    expect(screen.queryByTestId("run-failure-banner")).not.toBeInTheDocument();
    // No duplicate "Tạo lại đội" — exactly one recreate-team CTA total.
    expect(screen.queryByTestId("run-failure-cta-recreate-team")).not.toBeInTheDocument();
    expect(screen.getAllByText("Tạo lại đội")).toHaveLength(1);
  });

  it("R-4 — a run that failed EARLY (one node failed, rest pending) shows the FAILURE banner, NOT the stepless banner", async () => {
    getRunSpy.mockResolvedValue(
      run({ status: "failed", finished_at: "2026-06-09T01:02:00+00:00", error: "Activity task failed" }),
    );
    getAgentWorkSpy.mockResolvedValue(
      agentWork({
        status: "failed",
        nodes: [
          // First step actually ran and failed (has started_at + error).
          {
            ...node({ task_id: "a", agent_id: "agent_a", display_name: "An Quang", status: "failed" }),
            started_at: "2026-06-09T01:00:30+00:00",
            error: "ValueError: cannot parse amount column 'tien'",
          },
          // Downstream step never started — pending. This previously tripped
          // the stepless false-fire (`every(pending|queued)` ignored the failed
          // node because the predicate only saw the pending one in some runs).
          node({ task_id: "b", agent_id: "agent_b", display_name: "An Thu", status: "pending" }),
        ],
        edges: [{ from: "a", to: "b", type: "control" }],
      }),
    );

    renderPage();

    // The failure banner with the concrete reason shows…
    const reason = await screen.findByTestId("run-failure-reason");
    expect(reason).toHaveTextContent("ValueError: cannot parse amount column 'tien'");
    // …and the stepless banner does NOT (the run was not stepless).
    expect(screen.queryByTestId("run-stepless-banner")).not.toBeInTheDocument();
  });

  it("R-4 — a failed run where NO node started but downstream nodes are pending does NOT show the stepless banner (failure banner instead)", async () => {
    // Edge case: the run failed before any node started (e.g. preflight error)
    // but run.status=failed with a real run.error that is NOT NOT_RUNNABLE.
    // The OLD predicate would have shown the stepless banner; the tightened one
    // requires NOT_RUNNABLE or status=succeeded, so it shows the failure banner.
    getRunSpy.mockResolvedValue(
      run({ status: "failed", finished_at: "2026-06-09T01:00:10+00:00", error: "RuntimeError: preflight 500" }),
    );
    getAgentWorkSpy.mockResolvedValue(
      agentWork({
        status: "failed",
        nodes: [
          node({ task_id: "a", agent_id: "agent_a", display_name: "An Quang", status: "pending" }),
          node({ task_id: "b", agent_id: "agent_b", display_name: "An Thu", status: "pending" }),
        ],
        edges: [{ from: "a", to: "b", type: "control" }],
      }),
    );

    renderPage();

    expect(await screen.findByTestId("run-failure-banner")).toBeInTheDocument();
    expect(screen.getByTestId("run-failure-reason")).toHaveTextContent("RuntimeError: preflight 500");
    expect(screen.queryByTestId("run-stepless-banner")).not.toBeInTheDocument();
  });

  it("does NOT show the stepless banner while a run is still executing (pending nodes are normal)", async () => {
    getRunSpy.mockResolvedValue(run({ status: "running", finished_at: undefined }));
    getAgentWorkSpy.mockResolvedValue(
      agentWork({
        status: "running",
        nodes: [
          node({ task_id: "a", agent_id: "agent_a", display_name: "An Quang", status: "running" }),
          node({ task_id: "b", agent_id: "agent_b", display_name: "An Thu", status: "pending" }),
        ],
        edges: [{ from: "a", to: "b", type: "control" }],
      }),
    );

    renderPage();

    await screen.findByTestId("neon-agent-work-dag");
    expect(screen.queryByTestId("run-stepless-banner")).not.toBeInTheDocument();
  });

  it("keeps the genuine empty state when there are no nodes and no definition", async () => {
    getRunSpy.mockResolvedValue(run({ status: "succeeded" }));
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "succeeded", nodes: [] }));

    renderPage();

    await waitFor(() => expect(screen.getByTestId("run-status-pill")).toBeInTheDocument());
    // No definition resolved → no planned nodes → genuine empty placeholder, and
    // crucially NOT the stepless banner (which requires nodes to be present).
    expect(screen.getByText("Chưa có đồng đội nào được phân công.")).toBeInTheDocument();
    expect(screen.queryByTestId("run-stepless-banner")).not.toBeInTheDocument();
    expect(screen.queryByTestId("neon-agent-work-dag")).not.toBeInTheDocument();
  });
});
