/**
 * FE test — the authenticated opaque-id remediation flow (MR !394 package 2B, operation 5).
 *
 * Traces the whole exit-gate sentence through the real Sessions page:
 * transport only the opaque id → load the owner-authorized snapshot → select/capture a
 * SAME-PORTAL destination → apply all targets → invalidate/refetch → require
 * `alive/VERIFIED` → NOTIFY only (no auto-navigation); and every failure stays blocked
 * and renders the server's typed action.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import enMessages from "@/i18n/en.json";
import viMessages from "@/i18n/vi.json";
import { ApiError } from "@/lib/api-errors";
import type { ProbeOutcome, SessionRemediation } from "@/lib/sessionContracts";

vi.mock("@/components/LiveBrowserCapture", () => ({
  default: () => <div data-testid="browser-view" />,
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const navigateSpy = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return { ...actual, useNavigate: () => navigateSpy };
});

const listSessionsSpy = vi.fn();
const portalCatalogSpy = vi.fn();
const probeSessionSpy = vi.fn();
const getRemediationSpy = vi.fn();
const applyRemediationSpy = vi.fn();
const revokeSessionSpy = vi.fn();
const userSpy = vi.fn();

vi.mock("@/lib/api", async () => {
  const errors = await vi.importActual<typeof import("@/lib/api-errors")>("@/lib/api-errors");
  return {
    ApiError: errors.ApiError,
    api: {
      listSessions: () => listSessionsSpy(),
      portalCatalog: () => portalCatalogSpy(),
      probeSession: (id: string) => probeSessionSpy(id),
      getSessionRemediation: (id: string) => getRemediationSpy(id),
      applySessionRemediation: (...args: unknown[]) => applyRemediationSpy(...args),
      revokeSession: (id: string) => revokeSessionSpy(id),
      // R-04 resolver may fetch a name for a redacted (possibly revoked) key not in the
      // list cache; return a nameless stub so the row falls back to the key.
      getSession: (id: string) => Promise.resolve({ session_id: id }),
      startSession: vi.fn(),
      inheritSessionBindings: vi.fn(),
      bindSessionAgent: vi.fn(),
      transferSessionOwner: vi.fn(),
      renameSession: vi.fn(),
      user: () => userSpy(),
    },
  };
});

import SessionsV2 from "@/pages-next/Sessions";

const SNAPSHOT: SessionRemediation = {
  remediation_id: "rem_1",
  action: "relogin",
  state: "pending",
  tenant_id: "t1",
  owner_subject: "finance.lead",
  source_session_key: "sess_old",
  source_system: "bi_report",
  binding_targets: [
    { owner_kind: "recording", recording_id: "rec_1" },
    { owner_kind: "workflow", workflow_scope: "published", workflow_id: "wf_1", agent_id: "a1", recording_id: null },
    { owner_kind: "agent", agent_id: "a2", service_eligible: false, authorized_by: null, bound_by: "lead" },
  ],
  return_to: "/runs/run_9",
  created_at: "2026-07-26T09:00:00+00:00",
  expires_at: "2026-07-26T09:30:00+00:00",
  target_set_hash: "b".repeat(64),
};

const APPLIED = {
  remediation_id: "rem_1",
  state: "applied" as const,
  destination_session_key: "sess_new",
  updated: { recordings: 1, workflow_bindings: 1, agent_bindings: 1 },
  return_to: "/runs/run_9",
};

function session(over: Record<string, unknown> = {}) {
  return {
    session_id: "sess_new",
    name: "BI mới",
    source_system: "bi_report",
    target_url: "https://bi.fptshop.com.vn",
    status: "captured",
    expires_in_days: 30,
    capturer: "finance.lead",
    bound_agents: [],
    ...over,
  };
}

function outcome(over: Partial<ProbeOutcome> = {}): ProbeOutcome {
  return {
    session_key: "sess_new",
    status: "alive",
    reason: "VERIFIED",
    checked_at: "2026-07-26T09:05:00+00:00",
    target_source: "catalog",
    evidence_kind: "success_pattern",
    ...over,
  };
}

/** A canonical problem+json rejection, optionally carrying typed rows. */
function problem(status: number, code: string, extra: Record<string, unknown> = {}) {
  return new ApiError(status, "Conflict", JSON.stringify({
    type: `/problems/${code.toLowerCase().replace(/_/g, "-")}`,
    title: `Blocked: ${code}`,
    status,
    detail: `Server-localized detail for ${code}.`,
    instance: "/problem-instances/abc",
    code,
    category: status === 409 ? "conflict" : status === 403 ? "permission" : "validation",
    retryable: false,
    trace_id: "trace-1",
    resolution: { detail: `Fix ${code} like this.` },
    ...extra,
  }));
}

function renderSessions(
  search = "?remediation=rem_1",
  locale: "en" | "vi" = "en",
) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const messages = locale === "vi" ? viMessages : enMessages;
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale={locale} messages={messages as Record<string, string>}>
        <MemoryRouter initialEntries={[`/sessions${search}`]}>
          <Routes>
            <Route path="/sessions" element={<SessionsV2 />} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

async function chooseDestination(label: RegExp | string) {
  const user = userEvent.setup();
  await user.click(await screen.findByTestId("session-remediation-destination"));
  await user.click(await screen.findByRole("option", { name: label }));
  return user;
}

beforeEach(() => {
  navigateSpy.mockReset();
  listSessionsSpy.mockReset().mockResolvedValue([
    session(),
    session({ session_id: "sess_old", name: "BI cũ", status: "expired" }),
    session({ session_id: "sess_cqt", name: "CQT HNI", source_system: "cqt_portal" }),
  ]);
  portalCatalogSpy.mockReset().mockResolvedValue([]);
  probeSessionSpy.mockReset().mockResolvedValue(outcome());
  getRemediationSpy.mockReset().mockResolvedValue(SNAPSHOT);
  applyRemediationSpy.mockReset().mockResolvedValue(APPLIED);
  revokeSessionSpy.mockReset();
  userSpy.mockReset().mockReturnValue({ name: "Finance Lead", roles: [] });
  window.localStorage.setItem("agentops.token", "tok_123");
});

describe("remediation flow — load the owner-authorized snapshot", () => {
  it("loads it with the opaque id from the URL and nothing else", async () => {
    renderSessions();
    await waitFor(() => expect(getRemediationSpy).toHaveBeenCalledWith("rem_1"));
    expect(getRemediationSpy.mock.calls[0]).toHaveLength(1);
    const panel = await screen.findByTestId("session-remediation-panel");
    // The panel renders SERVER state: the action-specific title and the target counts.
    expect(panel.textContent).toMatch(/Move what used the expired session/i);
    expect(screen.getByTestId("session-remediation-counts").textContent)
      .toMatch(/1 recording\(s\), 1 workflow binding\(s\), 1 agent binding\(s\)/);
  });

  it.each([
    ["en" as const, /valid until/i],
    ["vi" as const, /còn hiệu lực đến/i],
  ])("treats a past expires_at as audit-only in %s", async (locale, forbiddenDeadline) => {
    getRemediationSpy.mockResolvedValue({
      ...SNAPSHOT,
      expires_at: "2020-01-01T00:30:00+00:00",
    });
    renderSessions("?remediation=rem_1", locale);
    const panel = await screen.findByTestId("session-remediation-panel");
    expect(panel).not.toHaveTextContent(forbiddenDeadline);
    expect(panel).not.toHaveTextContent(/2020/);
  });

  it("is not mounted at all without the id in the URL", async () => {
    renderSessions("");
    await waitFor(() => expect(listSessionsSpy).toHaveBeenCalled());
    expect(screen.queryByTestId("session-remediation-panel")).not.toBeInTheDocument();
    expect(getRemediationSpy).not.toHaveBeenCalled();
  });

  it("renders the typed load failure and offers no destination (404 REMEDIATION_NOT_FOUND)", async () => {
    getRemediationSpy.mockRejectedValue(problem(404, "REMEDIATION_NOT_FOUND"));
    renderSessions();
    const banner = await screen.findByTestId("session-remediation-load-error");
    // Canonical presentation: the server's own title/detail/resolution — never raw JSON.
    expect(banner.textContent).toContain("Blocked: REMEDIATION_NOT_FOUND");
    expect(banner.textContent).toContain("Server-localized detail for REMEDIATION_NOT_FOUND.");
    expect(banner.textContent).not.toMatch(/[{}]/);
    expect(screen.queryByTestId("session-remediation-apply")).not.toBeInTheDocument();
  });

  it("renders the typed load failure for 403 REMEDIATION_FORBIDDEN", async () => {
    getRemediationSpy.mockRejectedValue(problem(403, "REMEDIATION_FORBIDDEN"));
    renderSessions();
    const banner = await screen.findByTestId("session-remediation-load-error");
    expect(banner.textContent).toContain("Server-localized detail for REMEDIATION_FORBIDDEN.");
    expect(screen.queryByTestId("session-remediation-apply")).not.toBeInTheDocument();
  });

  it("shows the consumed/expired state instead of an apply CTA", async () => {
    getRemediationSpy.mockResolvedValue({ ...SNAPSHOT, state: "applied" });
    renderSessions();
    expect((await screen.findByTestId("session-remediation-state")).textContent)
      .toMatch(/already been applied/i);
    expect(screen.queryByTestId("session-remediation-apply")).not.toBeInTheDocument();
  });
});

describe("remediation flow — same-portal destination", () => {
  it("offers only same-portal candidates and never the source session", async () => {
    renderSessions();
    const user = userEvent.setup();
    await user.click(await screen.findByTestId("session-remediation-destination"));
    expect(await screen.findByRole("option", { name: "BI mới" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "CQT HNI" })).not.toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "BI cũ" })).not.toBeInTheDocument();
  });

  it("hints to capture a new login when no same-portal candidate exists", async () => {
    listSessionsSpy.mockResolvedValue([session({ session_id: "sess_cqt", source_system: "cqt_portal" })]);
    renderSessions();
    expect(await screen.findByTestId("session-remediation-no-destination")).toBeInTheDocument();
    expect(screen.getByTestId("session-remediation-apply")).toBeDisabled();
  });

  it("the capture CTA opens the new-session sheet", async () => {
    renderSessions();
    fireEvent.click(await screen.findByTestId("session-remediation-capture"));
    expect(await screen.findByText(/New login session|Phiên đăng nhập mới/i)).toBeInTheDocument();
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveAccessibleDescription(
      "Choose a system and open its sign-in window to create a new session.",
    );
  });
});

describe("remediation flow — apply, verify, notify (no navigation)", () => {
  it("applies with ONLY the id + destination, refetches, verifies alive/VERIFIED, then NOTIFIES (no navigation)", async () => {
    renderSessions();
    await chooseDestination("BI mới");
    const listCallsBefore = listSessionsSpy.mock.calls.length;
    fireEvent.click(screen.getByTestId("session-remediation-apply"));

    await waitFor(() => expect(applyRemediationSpy).toHaveBeenCalledTimes(1));
    // The client contributes the opaque id and the destination key — nothing else.
    expect(applyRemediationSpy.mock.calls[0]).toEqual(["rem_1", "sess_new"]);
    // Invalidate/refetch the session list, then require the typed liveness proof.
    await waitFor(() => expect(listSessionsSpy.mock.calls.length).toBeGreaterThan(listCallsBefore));
    await waitFor(() => expect(probeSessionSpy).toHaveBeenCalledWith("sess_new"));
    // spec session-rebind-ttl-decouple (return-routing): a successful rebind NOTIFIES only —
    // it must NOT navigate the user (the async verify can finish after they moved on).
    expect(navigateSpy).not.toHaveBeenCalled();
    // Verify passed → the flow is done, so the "not verified yet" notice never appears.
    expect(screen.queryByTestId("session-remediation-verify-notice")).not.toBeInTheDocument();
  });

  it("does NOT navigate after a successful apply — notify-only, ignoring return_to", async () => {
    applyRemediationSpy.mockResolvedValue({ ...APPLIED, return_to: "/runs/run_9" });
    renderSessions();
    await chooseDestination("BI mới");
    fireEvent.click(screen.getByTestId("session-remediation-apply"));
    await waitFor(() => expect(probeSessionSpy).toHaveBeenCalledWith("sess_new"));
    // return_to is no longer consumed on the client — the user is never relocated.
    expect(navigateSpy).not.toHaveBeenCalled();
  });

  it("stays BLOCKED when the destination is not alive/VERIFIED after the apply", async () => {
    probeSessionSpy.mockResolvedValue(
      outcome({ status: "unknown", reason: "SETTLE_CAP_EXHAUSTED", evidence_kind: "none" }),
    );
    renderSessions();
    await chooseDestination("BI mới");
    fireEvent.click(screen.getByTestId("session-remediation-apply"));

    const notice = await screen.findByTestId("session-remediation-verify-notice");
    expect(notice).toHaveAttribute("data-status", "unknown");
    expect(notice).toHaveAttribute("data-reason", "SETTLE_CAP_EXHAUSTED");
    expect(notice.textContent).toMatch(/not verified yet/i);
    expect(navigateSpy).not.toHaveBeenCalled();

    // "Check again" re-runs the verification; on success it clears the notice (phase done)
    // and NOTIFIES — still without navigating the user anywhere.
    probeSessionSpy.mockResolvedValue(outcome());
    fireEvent.click(screen.getByTestId("session-remediation-verify-again"));
    await waitFor(() =>
      expect(screen.queryByTestId("session-remediation-verify-notice")).not.toBeInTheDocument(),
    );
    expect(navigateSpy).not.toHaveBeenCalled();
  });

  it("stays blocked when the verification probe itself fails", async () => {
    probeSessionSpy.mockRejectedValue(new ApiError(429, "Too Many Requests", "{}"));
    renderSessions();
    await chooseDestination("BI mới");
    fireEvent.click(screen.getByTestId("session-remediation-apply"));
    await waitFor(() => expect(screen.getByTestId("session-remediation-error")).toBeInTheDocument());
    expect(navigateSpy).not.toHaveBeenCalled();
  });
});

describe("remediation flow — typed failures stay blocked", () => {
  // Every code of the frozen matrix, at the UI boundary. The banner renders the
  // canonical presentation (title · server-localized detail · resolution · trace id);
  // `apiErrors.test.ts` pins the FE i18n mapping each code also has.
  const CASES: Array<[number, string]> = [
    [409, "SESSION_NOT_READY"],
    [409, "SOURCE_SYSTEM_MISMATCH"],
    [409, "REMEDIATION_STALE"],
    [409, "REMEDIATION_ALREADY_APPLIED"],
    [409, "REMEDIATION_CONTEXT_MISSING"],
    [410, "REMEDIATION_EXPIRED"],
    [422, "VALIDATION_ERROR"],
    [500, "REMEDIATION_APPLY_FAILED"],
  ];

  it.each(CASES)("renders %s %s as a typed block and never resumes", async (status, code) => {
    applyRemediationSpy.mockRejectedValue(problem(status, code));
    renderSessions();
    await chooseDestination("BI mới");
    fireEvent.click(screen.getByTestId("session-remediation-apply"));
    const banner = await screen.findByTestId("session-remediation-error");
    expect(banner.textContent).toContain(`Blocked: ${code}`);
    expect(banner.textContent).toContain(`Server-localized detail for ${code}.`);
    expect(banner.textContent).toContain(`Fix ${code} like this.`);
    // Never a raw JSON body, never a navigation, and the flow stays actionable.
    expect(banner.textContent).not.toMatch(/[{}]/);
    expect(navigateSpy).not.toHaveBeenCalled();
    expect(screen.getByTestId("session-remediation-apply")).toBeInTheDocument();
  });

  it("marks the destination control invalid and bound to the error region", async () => {
    applyRemediationSpy.mockRejectedValue(problem(409, "SOURCE_SYSTEM_MISMATCH"));
    renderSessions();
    await chooseDestination("BI mới");
    fireEvent.click(screen.getByTestId("session-remediation-apply"));
    await screen.findByTestId("session-remediation-error");
    const control = screen.getByTestId("session-remediation-destination");
    expect(control).toHaveAttribute("aria-invalid", "true");
    const describedBy = control.getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();
    expect(document.getElementById(describedBy!)).toContainElement(
      screen.getByTestId("session-remediation-error"),
    );
  });

  it("renders the server's typed rows of a 409 SESSION_NOT_READY refusal", async () => {
    applyRemediationSpy.mockRejectedValue(problem(409, "SESSION_NOT_READY", {
      session_outcomes: [{
        session_key: "sess_new", status: "dead", reason: "AUTH_REQUIRED",
        checked_at: "2026-07-26T09:05:00+00:00", target_source: "catalog",
        evidence_kind: "auth_url", remediation_id: null, recommended_action: "relogin",
      }],
    }));
    renderSessions();
    await chooseDestination("BI mới");
    fireEvent.click(screen.getByTestId("session-remediation-apply"));

    const row = await screen.findByTestId("dead-session-row-sess_new");
    expect(row).toHaveAttribute("data-action", "relogin");
    expect(row.textContent).toMatch(/asked for a login again/i);
    expect(row.textContent).toMatch(/redirected to the login page/i);
    expect(navigateSpy).not.toHaveBeenCalled();
  });
});

describe("revoke hands over the server's descriptor id", () => {
  it("opens the repair flow with the opaque id the revoke returned", async () => {
    revokeSessionSpy.mockResolvedValue({
      status: "revoked", session_key: "sess_new", remediation_id: "rem_after_revoke",
    });
    renderSessions("");
    fireEvent.click((await screen.findAllByRole("button", { name: /^Revoke/i }))[0]);
    fireEvent.click(await screen.findByRole("button", { name: /^Revoke$/i }));
    await waitFor(() => expect(revokeSessionSpy).toHaveBeenCalledWith("sess_new"));
    await waitFor(() => expect(navigateSpy).toHaveBeenCalledWith("/sessions?remediation=rem_after_revoke"));
  });

  it("does NOT open a repair flow for a proven zero-owner revoke (null id)", async () => {
    revokeSessionSpy.mockResolvedValue({
      status: "revoked", session_key: "sess_new", remediation_id: null,
    });
    renderSessions("");
    fireEvent.click((await screen.findAllByRole("button", { name: /^Revoke/i }))[0]);
    fireEvent.click(await screen.findByRole("button", { name: /^Revoke$/i }));
    await waitFor(() => expect(revokeSessionSpy).toHaveBeenCalledTimes(1));
    expect(navigateSpy).not.toHaveBeenCalled();
  });
});
