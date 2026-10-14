import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import viMessages from "@/i18n/vi.json";

// ─── Mocks ───────────────────────────────────────────────────────────────────
// SSE is irrelevant to the banner; stub it so useAgentWork doesn't open a channel.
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
    listSessions: vi.fn().mockResolvedValue([]),
    bindSessionAgent: vi.fn().mockResolvedValue({ status: "bound" }),
  },
}));

import RunDetailV2, { mapErrorToCta, agentIdFromReason } from "@/pages-next/RunDetail";

// ─── Fixtures ─────────────────────────────────────────────────────────────────

// Captures the current location so CTA navigations can be asserted.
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
    status: "failed",
    phases: [],
    nodes: [],
    edges: [],
    handoffs: [],
    domains: [],
    trust_signals: null,
    ...overrides,
  };
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
        <MemoryRouter initialEntries={["/runs/run_1"]}>
          <LocationProbe />
          <Routes>
            <Route path="/runs/:id" element={<RunDetailV2 />} />
            {/* Stub CTA targets so navigations resolve without loading those
                pages. These MIRROR the real route table in App.tsx — note there
                is NO bare /templates/:id route, so "recreate team" must land on
                /teams/new (the real team-creation flow), not a fictitious detail
                route that would bounce to the catch-all /dashboard. */}
            <Route path="/workflows/:id/run" element={<div data-testid="page-run-new" />} />
            <Route path="/teams/new" element={<div data-testid="page-teams-new" />} />
            <Route path="/sessions" element={<div data-testid="page-sessions" />} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

describe("RunDetail failure banner (issue #8 Fix 4)", () => {
  beforeEach(() => {
    getRunSpy.mockReset();
    getAgentWorkSpy.mockReset();
  });

  it("prefers the first failed agent-work node error", async () => {
    getRunSpy.mockResolvedValue({
      run_id: "run_1", workflow_id: "finance.tax_reconciliation.v2",
      workflow_version: "1.0.0", status: "failed", started_at: "2026-06-08T01:00:00+00:00",
      error: "Activity task failed", inputs: {},
    });
    getAgentWorkSpy.mockResolvedValue(agentWork({
      nodes: [
        { task_id: "fetch_cqt", agent_id: "automation_cqt_browser", display_name: "An Quang",
          kind: "automation_browser", capability: "fetch.cqt", capability_label_vi: "Đọc tờ khai CQT",
          status: "failed", error: "session sess_x has no bound fetch agent" },
      ],
    }));

    renderPage();

    const banner = await screen.findByTestId("run-failure-banner");
    expect(banner).toBeInTheDocument();
    // Node error preferred over the generic run.error wrapper.
    expect(screen.getByTestId("run-failure-reason")).toHaveTextContent(
      "session sess_x has no bound fetch agent",
    );
  });

  it("falls back to run.error when no failed node carries an error", async () => {
    getRunSpy.mockResolvedValue({
      run_id: "run_1", workflow_id: "finance.tax_reconciliation.v2",
      workflow_version: "1.0.0", status: "failed", started_at: "2026-06-08T01:00:00+00:00",
      error: "workflow def not found: ghost-wf", inputs: {},
    });
    getAgentWorkSpy.mockResolvedValue(agentWork({ nodes: [] }));

    renderPage();

    const reason = await screen.findByTestId("run-failure-reason");
    expect(reason).toHaveTextContent("workflow def not found: ghost-wf");
  });

  it("does NOT render the failure banner for a succeeded run", async () => {
    getRunSpy.mockResolvedValue({
      run_id: "run_1", workflow_id: "finance.tax_reconciliation.v2",
      workflow_version: "1.0.0", status: "succeeded", started_at: "2026-06-08T01:00:00+00:00",
      finished_at: "2026-06-08T01:05:00+00:00", inputs: {},
    });
    getAgentWorkSpy.mockResolvedValue(agentWork({ status: "succeeded", nodes: [] }));

    renderPage();

    // Wait for the page to settle (status pill present), then assert no banner.
    await waitFor(() => expect(screen.getByTestId("run-status-pill")).toBeInTheDocument());
    expect(screen.queryByTestId("run-failure-banner")).not.toBeInTheDocument();
  });
});

// ─── R-4 — detailed reason + CTA buttons ───────────────────────────────────────

describe("RunDetail failure CTAs (R-4)", () => {
  beforeEach(() => {
    getRunSpy.mockReset();
    getAgentWorkSpy.mockReset();
  });

  it("a generic ValueError shows the concrete reason + Rerun + View-details CTAs (not 'Activity task failed')", async () => {
    getRunSpy.mockResolvedValue({
      run_id: "run_1", workflow_id: "finance.tax_reconciliation.v2",
      workflow_version: "1.0.0", status: "failed", started_at: "2026-06-08T01:00:00+00:00",
      // The opaque Temporal wrapper that the user complained about.
      error: "Activity task failed", inputs: { period: "2026-05" },
    });
    getAgentWorkSpy.mockResolvedValue(agentWork({
      nodes: [
        { task_id: "normalize", agent_id: "data_normalizer", display_name: "An Thu",
          kind: "data_transform", capability: "transform.x", capability_label_vi: "Chuẩn hoá",
          status: "failed", error: "ValueError: cannot parse amount column 'tien'" },
        // Downstream node never started — must NOT trip the stepless banner.
        { task_id: "reconcile", agent_id: "reconciler", display_name: "An Tin",
          kind: "data_transform", capability: "transform.y", capability_label_vi: "Đối soát",
          status: "pending" },
      ],
    }));

    renderPage();

    // Concrete per-step reason, not the opaque wrapper.
    const reason = await screen.findByTestId("run-failure-reason");
    expect(reason).toHaveTextContent("ValueError: cannot parse amount column 'tien'");
    expect(reason).not.toHaveTextContent("Activity task failed");

    // Generic category → Rerun + View-details, no recreate/session/support.
    expect(screen.getByTestId("run-failure-cta-rerun")).toBeInTheDocument();
    expect(screen.getByTestId("run-failure-cta-view-details")).toBeInTheDocument();
    expect(screen.queryByTestId("run-failure-cta-recreate-team")).not.toBeInTheDocument();
    expect(screen.queryByTestId("run-failure-cta-new-session")).not.toBeInTheDocument();
    expect(screen.queryByTestId("run-failure-cta-support")).not.toBeInTheDocument();

    // The stepless banner must NOT show — this run executed an activity.
    expect(screen.queryByTestId("run-stepless-banner")).not.toBeInTheDocument();

    // View-details reveals the raw error block.
    expect(screen.queryByTestId("run-failure-raw")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("run-failure-cta-view-details"));
    expect(await screen.findByTestId("run-failure-raw")).toBeInTheDocument();
  });

  it("Rerun navigates to the RunNew wizard prefilled with run.inputs", async () => {
    getRunSpy.mockResolvedValue({
      run_id: "run_1", workflow_id: "finance.tax_reconciliation.v2",
      workflow_version: "1.0.0", status: "failed", started_at: "2026-06-08T01:00:00+00:00",
      error: "RuntimeError: downstream 500", inputs: { period: "2026-05" },
    });
    getAgentWorkSpy.mockResolvedValue(agentWork({ nodes: [] }));

    renderPage();

    const rerun = await screen.findByTestId("run-failure-cta-rerun");
    fireEvent.click(rerun);
    await waitFor(() =>
      expect(screen.getByTestId("loc-display")).toHaveTextContent(
        "/workflows/finance.tax_reconciliation.v2/run",
      ),
    );
    // Prefill carried via router state.
    expect(screen.getByTestId("loc-state")).toHaveTextContent("2026-05");
  });

  it("a NOT_RUNNABLE failure shows the recreate-team CTA (no rerun)", async () => {
    getRunSpy.mockResolvedValue({
      run_id: "run_1", workflow_id: "finance.tax_reconciliation.v2",
      workflow_version: "1.0.0", status: "failed", started_at: "2026-06-08T01:00:00+00:00",
      error: "NOT_RUNNABLE: workflow has no runnable steps", inputs: {},
    });
    getAgentWorkSpy.mockResolvedValue(agentWork({ nodes: [] }));

    renderPage();

    const cta = await screen.findByTestId("run-failure-cta-recreate-team");
    expect(cta).toBeInTheDocument();
    expect(screen.queryByTestId("run-failure-cta-rerun")).not.toBeInTheDocument();

    fireEvent.click(cta);
    // "Recreate team" routes to the real team-creation flow (/teams/new), NOT a
    // non-existent /templates/:id detail page (which would bounce to /dashboard).
    await waitFor(() =>
      expect(screen.getByTestId("loc-display")).toHaveTextContent("/teams/new"),
    );
  });

  it("a session-expired failure shows new-session + rerun CTAs", async () => {
    getRunSpy.mockResolvedValue({
      run_id: "run_1", workflow_id: "finance.tax_reconciliation.v2",
      workflow_version: "1.0.0", status: "failed", started_at: "2026-06-08T01:00:00+00:00",
      error: "SESSION_EXPIRED: bound session sess_x is expired", inputs: {},
    });
    getAgentWorkSpy.mockResolvedValue(agentWork({ nodes: [] }));

    renderPage();

    const newSession = await screen.findByTestId("run-failure-cta-new-session");
    expect(newSession).toBeInTheDocument();
    expect(screen.getByTestId("run-failure-cta-rerun")).toBeInTheDocument();

    // The session CTA now opens the bind dialog (choose an existing session, or create
    // new) instead of a context-less /sessions jump. The "create new" action navigates.
    fireEvent.click(newSession);
    const createNew = await screen.findByTestId("bind-session-create-new");
    fireEvent.click(createNew);
    await waitFor(() =>
      expect(screen.getByTestId("loc-display")).toHaveTextContent("/sessions"),
    );
  });

  it("a 'no bound fetch agent' failure classifies as session (not generic)", async () => {
    getRunSpy.mockResolvedValue({
      run_id: "run_1", workflow_id: "finance.tax_reconciliation.v2",
      workflow_version: "1.0.0", status: "failed", started_at: "2026-06-08T01:00:00+00:00",
      error: "Activity task failed", inputs: {},
    });
    getAgentWorkSpy.mockResolvedValue(agentWork({
      nodes: [
        { task_id: "fetch_cqt", agent_id: "automation_cqt_browser", display_name: "An Quang",
          kind: "automation_browser", capability: "fetch.cqt", capability_label_vi: "Đọc tờ khai CQT",
          status: "failed", error: "session sess_x has no bound fetch agent" },
      ],
    }));

    renderPage();

    expect(await screen.findByTestId("run-failure-cta-new-session")).toBeInTheDocument();
    expect(screen.getByTestId("run-failure-cta-rerun")).toBeInTheDocument();
  });

  it("a run-level SessionNotBound error (no failed node) still resolves the agent and shows the picker", async () => {
    // The exact screenshot bug: a browser-recording fetch fails at the activity
    // level, so there is NO failed work-node carrying agent_id — only the run-level
    // error. The bind dialog must recover the agent from the reason string and show
    // the session picker, NOT the dead-end "bind manually" (noAgent) fallback.
    getRunSpy.mockResolvedValue({
      run_id: "run_1", workflow_id: "wf_951b733d8617",
      workflow_version: "1.0.0", status: "failed", started_at: "2026-06-08T01:00:00+00:00",
      error:
        "RuntimeError: browser-recording fetch 'op_fetch_frt_sale_transaction_report' " +
        "(recording rec_abe72e5fa2a6) has no bound login session for agent " +
        "'frt_sale_transaction_report' — bind a session at run start",
      inputs: {},
    });
    getAgentWorkSpy.mockResolvedValue(agentWork({ nodes: [] }));

    renderPage();

    fireEvent.click(await screen.findByTestId("run-failure-cta-new-session"));
    // Dialog opens on the picker path: with no bindable sessions it shows the empty
    // state (prompting create-new) — crucially NOT the noAgent dead-end.
    expect(await screen.findByText(viMessages["run.bindSession.empty"])).toBeInTheDocument();
    expect(screen.queryByText(viMessages["run.bindSession.noAgent"])).not.toBeInTheDocument();
  });

  it("a recording-replay 'session unavailable' failure shows the bind CTA (not a generic dead-end)", async () => {
    // run_f6c4e4585b6e465c: the agent's BOUND login session expired, so the replay
    // raises SessionNotBoundError("…bound login session is unavailable…for agent '…'").
    // This must classify as SESSION (→ bind CTA), not 'generic' (the "không còn luồng
    // gắn phiên" dead-end). The reason also embeds agent '<id>' so the dialog targets it.
    getRunSpy.mockResolvedValue({
      run_id: "run_1", workflow_id: "wf_951b733d8617",
      workflow_version: "1.0.0", status: "failed", started_at: "2026-06-26T02:06:42+00:00",
      error:
        "recording replay for agent 'frt_sale_transaction_report' could not start — its " +
        "bound login session is unavailable or expired; bind a fresh login session for " +
        "this step and re-run",
      inputs: {},
    });
    getAgentWorkSpy.mockResolvedValue(agentWork({ nodes: [] }));

    renderPage();

    fireEvent.click(await screen.findByTestId("run-failure-cta-new-session"));
    // Picker path (agent resolved from the reason) — NOT the noAgent dead-end.
    expect(await screen.findByText(viMessages["run.bindSession.empty"])).toBeInTheDocument();
    expect(screen.queryByText(viMessages["run.bindSession.noAgent"])).not.toBeInTheDocument();
  });

  it("a PermissionError failure shows support + view-details CTAs (no rerun)", async () => {
    getRunSpy.mockResolvedValue({
      run_id: "run_1", workflow_id: "finance.tax_reconciliation.v2",
      workflow_version: "1.0.0", status: "failed", started_at: "2026-06-08T01:00:00+00:00",
      error: "PermissionError: Access denied for capability fetch.cqt", inputs: {},
    });
    getAgentWorkSpy.mockResolvedValue(agentWork({ nodes: [] }));

    renderPage();

    expect(await screen.findByTestId("run-failure-cta-support")).toBeInTheDocument();
    expect(screen.getByTestId("run-failure-cta-view-details")).toBeInTheDocument();
    expect(screen.queryByTestId("run-failure-cta-rerun")).not.toBeInTheDocument();
  });
});

describe("mapErrorToCta classifier (R-4)", () => {
  it("classifies each category", () => {
    expect(mapErrorToCta("NOT_RUNNABLE: x").category).toBe("not_runnable");
    expect(mapErrorToCta("SESSION_EXPIRED").category).toBe("session");
    expect(mapErrorToCta("session expired").category).toBe("session");
    expect(mapErrorToCta("session sess_x has no bound fetch agent").category).toBe("session");
    // recording-replay "session unavailable" (bound login session expired) → session,
    // and the typed SessionNotBoundError remediation message → session too.
    expect(mapErrorToCta("recording replay failed: session unavailable").category).toBe("session");
    expect(
      mapErrorToCta(
        "recording replay for agent 'frt_sale_transaction_report' could not start — its " +
        "bound login session is unavailable or expired; bind a fresh login session",
      ).category,
    ).toBe("session");
    expect(mapErrorToCta("PermissionError: nope").category).toBe("permission");
    expect(mapErrorToCta("Access denied").category).toBe("permission");
    expect(mapErrorToCta("ValueError: boom").category).toBe("generic");
    expect(mapErrorToCta(null).category).toBe("generic");
    expect(mapErrorToCta(undefined).category).toBe("generic");
  });
});

describe("agentIdFromReason", () => {
  it("extracts the agent id from a SessionNotBound reason", () => {
    expect(
      agentIdFromReason(
        "browser-recording fetch 'op_x' (recording rec_y) has no bound login " +
        "session for agent 'frt_sale_transaction_report' — bind a session at run start",
      ),
    ).toBe("frt_sale_transaction_report");
  });
  it("handles double quotes and returns undefined when absent", () => {
    expect(agentIdFromReason('no bound session for agent "automation_cqt_browser"')).toBe(
      "automation_cqt_browser",
    );
    expect(agentIdFromReason("SESSION_EXPIRED: bound session sess_x is expired")).toBeUndefined();
    expect(agentIdFromReason(null)).toBeUndefined();
    expect(agentIdFromReason(undefined)).toBeUndefined();
  });
});
