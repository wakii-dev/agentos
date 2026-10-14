import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { axe } from "jest-axe";
import viMessages from "@/i18n/vi.json";

// ─── Mocks ───────────────────────────────────────────────────────────────────

const sampleDiagnosis = {
  scope: { tenant_id: "fptshop", domain: null, window: { from: "a", to: "b" } },
  run_count: 12,
  weights: { wait: 0.4, escalation: 0.25, retry: 0.2, blocked: 0.15 },
  pending_sla_hours: 24,
  bottlenecks: [
    {
      kind: "gate", ref: "gate:approval", label: "Approval gate",
      signals: {
        p95_wait_ms: 7200000, p50_wait_ms: 3600000, max_wait_ms: 10800000,
        pending_n: 2, oldest_pending_ms: null, escalation_density: 0.3,
        retry_rate: 0.1, blocked_blast_radius: 4, handoff_failure_rate: null,
      },
      sample_n: 8, low_confidence: false, composite: 0.82, rank: 1,
      top_reasons: ["wait"], dominant_error_code: null,
      evidence: [{ run_id: "run_1", step_id: "s1" }],
    },
  ],
};

const sampleGoals = {
  workspace: "fptshop", domain: null,
  objectives: [
    {
      objective_id: "obj_1", workspace: "fptshop", domain: "finance",
      title: "Reduce escalation", metric_key: "escalation_rate",
      direction: "decrease", baseline_value: 0.4, baseline_at: "2026-01-01T00:00:00Z",
      target_value: 0.2, horizon_date: "2026-07-01", bottleneck_ref: null,
      created_by: "u", created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
      status: "on_track", realized_value: 0.3, trackable: true,
      progress_pct: 50, expected_value: 0.3,
    },
  ],
};

vi.mock("@/lib/api", () => ({
  api: {
    isAuthed: vi.fn(() => true),
    user: vi.fn(() => ({ name: "Lead", roles: ["finance.tax_lead"] })),
    diagnosisBottlenecks: vi.fn(() => Promise.resolve(sampleDiagnosis)),
    diagnosisEvidence: vi.fn(() => Promise.resolve({
      ref: "gate:approval", kind: "gate", label: "Approval gate",
      evidence: [{ run_id: "run_1" }], signals: sampleDiagnosis.bottlenecks[0].signals,
    })),
    listGoals: vi.fn(() => Promise.resolve(sampleGoals)),
    goalMetrics: vi.fn(() => Promise.resolve({
      metrics: [{ key: "escalation_rate", unit: "ratio", direction: "decrease" }],
    })),
    goalSeries: vi.fn(() => Promise.resolve({
      objective: sampleGoals.objectives[0],
      series: [{ observed_at: "2026-04-01T00:00:00Z", realized_value: 0.3, expected_value: 0.3, status_at_point: "on_track" }],
    })),
    createGoal: vi.fn(() => Promise.resolve(sampleGoals.objectives[0])),
    createGoalFromBottleneck: vi.fn(() => Promise.resolve(sampleGoals.objectives[0])),
    updateGoal: vi.fn(() => Promise.resolve(sampleGoals.objectives[0])),
  },
}));

const AXE_OPTS = { rules: { "heading-order": { enabled: false } } };

function createWrapper(route = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return function Wrapper({ children }: { children: React.ReactNode }) {
    return (
      <QueryClientProvider client={qc}>
        <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
          <MemoryRouter initialEntries={[route]}>{children}</MemoryRouter>
        </IntlProvider>
      </QueryClientProvider>
    );
  };
}

// ─── Bottlenecks ───────────────────────────────────────────────────────────────

describe("Bottlenecks (insights)", () => {
  let Bottlenecks: React.ComponentType;
  beforeEach(async () => {
    vi.clearAllMocks();
    Bottlenecks = (await import("@/pages-next/insights/Bottlenecks")).default;
  });

  it("renders the ranked bottleneck and KPI cards", async () => {
    render(<Bottlenecks />, { wrapper: createWrapper("/insights/bottlenecks") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    expect(await screen.findAllByText(/Approval gate/)).not.toHaveLength(0);
  });

  it("opens the evidence drawer on row click with a create-objective link", async () => {
    const user = userEvent.setup();
    render(<Bottlenecks />, { wrapper: createWrapper("/insights/bottlenecks") });
    const labels = await screen.findAllByText("Approval gate");
    // The table cell is the last occurrence (KPI card renders it first).
    await user.click(labels[labels.length - 1]);
    await waitFor(() => {
      const link = screen.getByRole("link", { name: /tạo mục tiêu|create objective/i });
      expect(link.getAttribute("href")).toContain("/insights/goals?from_bottleneck=");
    });
  });

  it("has no a11y violations", async () => {
    const { container } = render(<Bottlenecks />, { wrapper: createWrapper("/insights/bottlenecks") });
    // Deterministic settle: the bottleneck label only renders once diagnosisBottlenecks
    // resolves and React commits the loaded state inside act() — replaces a fixed
    // setTimeout(120) race that let the data-load update fire outside act() (act() warning
    // + flake source). findAllByText resolves only when the loaded label is in the DOM.
    await screen.findAllByText("Approval gate");
    const results = await axe(container, AXE_OPTS);
    expect(results).toHaveNoViolations();
  });
});

// ─── Goals ─────────────────────────────────────────────────────────────────────

describe("Goals (insights)", () => {
  let Goals: React.ComponentType;
  beforeEach(async () => {
    vi.clearAllMocks();
    Goals = (await import("@/pages-next/insights/Goals")).default;
  });

  it("renders objective card with status + progress", async () => {
    render(<Goals />, { wrapper: createWrapper("/insights/goals") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    expect(await screen.findByText("Reduce escalation")).toBeInTheDocument();
    expect(screen.getByText("50%")).toBeInTheDocument();
  });

  it("pre-fills the create form from a bottleneck deep-link (R-10)", async () => {
    render(<Goals />, {
      wrapper: createWrapper("/insights/goals?from_bottleneck=gate:approval&kind=gate&label=Approval%20gate"),
    });
    await waitFor(() => {
      expect(screen.getAllByText(/from bottleneck|từ điểm nghẽn/i).length).toBeGreaterThan(0);
    });
  });

  it("has no a11y violations", async () => {
    const { container } = render(<Goals />, { wrapper: createWrapper("/insights/goals") });
    // Deterministic settle: the objective title only renders once listGoals resolves and
    // React commits the loaded state inside act() — replaces a fixed setTimeout(120) race.
    await screen.findByText("Reduce escalation");
    const results = await axe(container, AXE_OPTS);
    expect(results).toHaveNoViolations();
  });
});
