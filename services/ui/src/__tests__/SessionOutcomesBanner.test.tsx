/**
 * FE test — the typed session-refusal banner (MR !394 package 2B, operation 5).
 *
 * Replaces the pre-2B `DeadSessionsBanner` test: the wire rows are now
 * `session_outcomes[]` (`ProbeOutcome` + `remediation_id` + `recommended_action`), so the
 * banner renders the SERVER's action per row instead of guessing one from the reason, and
 * the repair CTA transports the opaque id alone.
 *
 * Covers: per-row typed action + CTA copy, the opaque-id-only repair link, the retry row
 * re-submitting through the server gate, the configure row, the descriptor-less
 * relogin/rebind fallback, redaction (no name/owner/bound-agent columns exist any more),
 * the always-enabled rerun CTA and the optimistic per-row fade.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import enMessages from "@/i18n/en.json";
import { SessionOutcomesBanner } from "@/components/composite/SessionOutcomesBanner";
import { ctaKeyFor } from "@/components/composite/SessionOutcomeRow";
import type { RunSessionOutcome } from "@/lib/sessionContracts";
import type { SessionRow } from "@/pages-next/SessionsModel";

const navigateSpy = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return { ...actual, useNavigate: () => navigateSpy };
});

const CHECKED_AT = "2026-07-26T09:00:00+00:00";

/** One row per action lane the producer can emit. */
const ROWS: RunSessionOutcome[] = [
  {
    session_key: "sess_expired", status: "dead", reason: "EXPIRED", checked_at: CHECKED_AT,
    target_source: "catalog", evidence_kind: "metadata",
    remediation_id: "rem_relogin", recommended_action: "relogin",
  },
  {
    session_key: "sess_revoked", status: "dead", reason: "REVOKED", checked_at: CHECKED_AT,
    target_source: "catalog", evidence_kind: "metadata",
    remediation_id: null, recommended_action: "rebind",
  },
  {
    session_key: "sess_timeout", status: "unknown", reason: "TIMEOUT", checked_at: CHECKED_AT,
    target_source: "explicit", evidence_kind: "infra",
    remediation_id: null, recommended_action: "retry",
  },
  {
    session_key: "sess_unprobeable", status: "unknown", reason: "UNPROBEABLE", checked_at: CHECKED_AT,
    target_source: "none", evidence_kind: "none",
    remediation_id: null, recommended_action: "configure",
  },
];

function renderBanner(
  outcomes: RunSessionOutcome[] = ROWS,
  props: Partial<Parameters<typeof SessionOutcomesBanner>[0]> = {},
  sessions?: SessionRow[],
) {
  // session-name-continuity R-03: the banner resolves friendly names from the
  // ['sessions'] query cache, so it needs a QueryClientProvider. Seed the cache when a
  // test wants a name resolved; leave it empty to exercise the key-only fallback.
  const qc = new QueryClient();
  if (sessions) qc.setQueryData(["sessions"], sessions);
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter>
          <SessionOutcomesBanner outcomes={outcomes} {...props} />
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => navigateSpy.mockReset());

describe("ctaKeyFor", () => {
  it("uses the repair CTA when the server holds a descriptor, else the typed action", () => {
    expect(ctaKeyFor(ROWS[0])).toBe("sessionOutcome.action.repair");
    expect(ctaKeyFor(ROWS[1])).toBe("sessionOutcome.action.rebind");
    expect(ctaKeyFor(ROWS[2])).toBe("sessionOutcome.action.retry");
    expect(ctaKeyFor(ROWS[3])).toBe("sessionOutcome.action.configure");
  });
});

describe("SessionOutcomesBanner — typed per-row rendering", () => {
  it("renders one row per blocking session with its reason, status and action", () => {
    renderBanner();
    for (const row of ROWS) {
      const el = screen.getByTestId(`dead-session-row-${row.session_key}`);
      expect(el).toHaveAttribute("data-status", row.status);
      expect(el).toHaveAttribute("data-reason", row.reason);
      expect(el).toHaveAttribute("data-action", row.recommended_action);
    }
    expect(screen.getByText(/This session expired/i)).toBeInTheDocument();
    expect(screen.getByText(/revoked — capture a new session/i)).toBeInTheDocument();
    expect(screen.getByText(/check timed out/i)).toBeInTheDocument();
    expect(screen.getByText(/cannot be checked yet/i)).toBeInTheDocument();
  });

  it("labels each CTA from the server action (repair when a descriptor exists)", () => {
    renderBanner();
    const cta = (key: string) => screen.getByTestId(`dead-session-action-${key}`);
    expect(cta("sess_expired")).toHaveTextContent(/Repair session/i);
    expect(cta("sess_revoked")).toHaveTextContent(/Capture a new session/i);
    expect(cta("sess_timeout")).toHaveTextContent(/Try again/i);
    expect(cta("sess_unprobeable")).toHaveTextContent(/Check configuration/i);
  });

  it("shows the REDACTED evidence classification only — never a URL or DOM excerpt", () => {
    renderBanner();
    const row = screen.getByTestId("dead-session-row-sess_expired");
    expect(row.textContent).toMatch(/Evidence: stored session record/);
    // The lossy pre-2B columns are gone by design.
    expect(row.textContent).not.toMatch(/owner|bound|http/i);
  });
});

describe("SessionOutcomesBanner — friendly name resolution (R-03/R-04)", () => {
  it("shows the resolved session name when the ['sessions'] cache has it", () => {
    renderBanner([ROWS[0]], {}, [
      { session_id: "sess_expired", source_system: "cqt_portal", name: "Đối soát CQT HCM" },
    ] as SessionRow[]);
    const row = screen.getByTestId("dead-session-row-sess_expired");
    // Friendly name is the primary label…
    expect(within(row).getByText("Đối soát CQT HCM")).toBeInTheDocument();
    // …and the key stays visible as the unambiguous identifier.
    expect(row.textContent).toContain("sess_expired");
  });

  it("falls back to the bare key when the cache has no name for it", () => {
    renderBanner([ROWS[0]]); // no sessions seeded → resolver returns undefined
    const row = screen.getByTestId("dead-session-row-sess_expired");
    expect(within(row).getByText("sess_expired")).toBeInTheDocument();
  });
});

describe("SessionOutcomesBanner — routing per typed action", () => {
  it("a descriptor row deep-links with the opaque id and NOTHING else", () => {
    renderBanner();
    fireEvent.click(screen.getByTestId("dead-session-action-sess_expired"));
    expect(navigateSpy).toHaveBeenCalledTimes(1);
    const url = new URL(String(navigateSpy.mock.calls[0][0]), "https://agentops.test");
    expect(url.pathname).toBe("/sessions");
    expect([...url.searchParams.entries()]).toEqual([["remediation", "rem_relogin"]]);
  });

  it("a descriptor-less rebind row offers generic Sessions capture only", () => {
    // No remediation id means no immutable target set / agent context exists. The
    // fallback may promise only the real generic capture surface, never auto-bind.
    renderBanner();
    const row = screen.getByTestId("dead-session-row-sess_revoked");
    expect(row).toHaveTextContent(/capture a new session/i);
    expect(row).not.toHaveTextContent(/bind another session/i);
    fireEvent.click(screen.getByTestId("dead-session-action-sess_revoked"));
    expect(navigateSpy).toHaveBeenCalledTimes(1);
    expect(navigateSpy).toHaveBeenCalledWith("/sessions");
  });

  it("a descriptor-less relogin row flags the (still-listed) session for scroll", () => {
    // EXPIRED/relogin sessions stay visible in the list, so a cosmetic highlight is useful.
    const reloginNoDesc = { ...ROWS[0], remediation_id: null }; // sess_expired, relogin, no id
    renderBanner([reloginNoDesc]);
    fireEvent.click(screen.getByTestId("dead-session-action-sess_expired"));
    expect(navigateSpy).toHaveBeenCalledWith("/sessions?highlight=sess_expired");
  });

  it("a retry row re-submits through the server gate instead of navigating", () => {
    const onRerun = vi.fn();
    renderBanner(ROWS, { onRerun });
    fireEvent.click(screen.getByTestId("dead-session-action-sess_timeout"));
    expect(onRerun).toHaveBeenCalledTimes(1);
    expect(navigateSpy).not.toHaveBeenCalled();
  });

  it("a configure row sends the owner to the sessions page", () => {
    renderBanner();
    fireEvent.click(screen.getByTestId("dead-session-action-sess_unprobeable"));
    expect(navigateSpy).toHaveBeenCalledWith("/sessions");
  });
});

describe("SessionOutcomesBanner — rerun affordance", () => {
  it("rerun is ALWAYS enabled: the next submit re-validates every session server-side", () => {
    renderBanner();
    expect(screen.getByTestId("dead-sessions-rerun")).not.toBeDisabled();
    fireEvent.click(screen.getByTestId("dead-session-action-sess_expired"));
    expect(screen.getByTestId("dead-sessions-rerun")).not.toBeDisabled();
  });

  it("rerun without onRerun navigates to the workflow run form with the last inputs", () => {
    renderBanner(ROWS, { workflowId: "wf_1", rerunInputs: { report_date: "2026-03-15" } });
    fireEvent.click(screen.getByTestId("dead-sessions-rerun"));
    expect(navigateSpy).toHaveBeenCalledWith(
      "/workflows/wf_1/run",
      { state: { prefillInputs: { report_date: "2026-03-15" } } },
    );
  });

  it("fades an actioned row (visual cue only) and disables its CTA", () => {
    renderBanner();
    fireEvent.click(screen.getByTestId("dead-session-action-sess_expired"));
    const row = screen.getByTestId("dead-session-row-sess_expired");
    expect(row.className).toMatch(/opacity/);
    expect(within(row).getByTestId("dead-session-action-sess_expired")).toBeDisabled();
  });
});
