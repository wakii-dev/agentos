/**
 * FE test — the ONE session-aware error surface (MR !394 package 2B, operation 5).
 *
 * Both dispatch-lane surfaces (RunNew and the team-creation wizard's phase banner) render
 * through this component, so it is the single place where "did the server refuse because
 * of a login session?" is decided. Two branches, one rule:
 *   409 + top-level `session_outcomes[]` ⇒ typed per-row banner with the SERVER action;
 *   anything else                        ⇒ the canonical ErrorMessage presentation.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import enMessages from "@/i18n/en.json";
import { ApiError } from "@/lib/api-errors";
import { SessionAwareErrorBanner } from "@/components/composite/SessionAwareErrorBanner";

const navigateSpy = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return { ...actual, useNavigate: () => navigateSpy };
});

function problem(code: string, extra: Record<string, unknown> = {}) {
  return new ApiError(409, "Conflict", JSON.stringify({
    type: "/problems/session-not-ready",
    title: "Login sessions are not ready",
    status: 409,
    detail: "One or more login sessions could not be verified for this run.",
    instance: "/problem-instances/x",
    code,
    category: "conflict",
    retryable: false,
    trace_id: "trace-9",
    ...extra,
  }));
}

const OUTCOME = {
  session_key: "sess_cqt", status: "unknown", reason: "PROBE_UNAVAILABLE",
  checked_at: "2026-07-26T09:00:00+00:00", target_source: "catalog",
  evidence_kind: "infra", remediation_id: null, recommended_action: "retry",
};

function renderBanner(error: unknown, onRerun?: () => void) {
  // The refusal banner now resolves session names from the ['sessions'] query cache
  // (session-name-continuity R-03), so it needs a QueryClientProvider ancestor.
  const qc = new QueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter>
          <SessionAwareErrorBanner
            error={error}
            surface="team_creation.trial"
            id="team-creation-phase-error"
            data-testid="phase-error"
            onRerun={onRerun}
          />
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => navigateSpy.mockReset());

describe("SessionAwareErrorBanner", () => {
  it("renders the typed per-row banner for a 409 carrying session_outcomes", () => {
    renderBanner(problem("SESSION_NOT_READY", { session_outcomes: [OUTCOME] }));
    expect(screen.getByTestId("dead-sessions-banner")).toBeInTheDocument();
    expect(screen.queryByTestId("phase-error")).not.toBeInTheDocument();
    const row = screen.getByTestId("dead-session-row-sess_cqt");
    expect(row).toHaveAttribute("data-action", "retry");
    expect(row).toHaveAttribute("data-status", "unknown");
  });

  it("a retry row re-submits through the same server gate (trial lane rerun)", () => {
    const onRerun = vi.fn();
    renderBanner(problem("SESSION_NOT_READY", { session_outcomes: [OUTCOME] }), onRerun);
    fireEvent.click(screen.getByTestId("dead-session-action-sess_cqt"));
    expect(onRerun).toHaveBeenCalledTimes(1);
    expect(navigateSpy).not.toHaveBeenCalled();
  });

  it("falls back to the canonical presentation for any other error", () => {
    renderBanner(problem("WORKFLOW_CONTRACT_INVALID"));
    const banner = screen.getByTestId("phase-error");
    expect(banner).toHaveAttribute("role", "alert");
    expect(banner.textContent).toContain("Login sessions are not ready");
    expect(screen.queryByTestId("dead-sessions-banner")).not.toBeInTheDocument();
  });

  it("ignores an empty session_outcomes extension (nothing to action)", () => {
    renderBanner(problem("SESSION_NOT_READY", { session_outcomes: [] }));
    expect(screen.getByTestId("phase-error")).toBeInTheDocument();
    expect(screen.queryByTestId("dead-sessions-banner")).not.toBeInTheDocument();
  });
});
