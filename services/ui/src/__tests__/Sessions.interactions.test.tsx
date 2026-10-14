/**
 * Sessions page — interaction coverage for src/pages-next/Sessions.tsx.
 *
 * The existing pages-v2.test.tsx only smoke-renders the empty state. This suite
 * EXERCISES the page's handlers / sub-components:
 *   - SessionTile rendering for active / expiring-soon / expired sessions
 *     (drives resolveSystem, systemLabel, computeDaysUntil, statusProps)
 *   - revoke (active) → ConfirmDialog → revokeMutation → revokeSession + toast
 *   - delete (expired) → ConfirmDialog "remove" wording → revokeMutation
 *   - admin transfer flow → TransferOwnerDialog → transferSessionOwner + toast
 *   - re-login (expired) → startSession → BrowserView sheet opens
 *   - NewSessionSheet open → entity buttons → startSession (catalog-driven)
 *   - error + loading branches
 *
 * Uses en messages per the test-writing brief. BrowserView is mocked (its real
 * WebSocket plumbing is irrelevant here and tested elsewhere). SSE is irrelevant.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import enMessages from "@/i18n/en.json";

// ─── Mocks ───────────────────────────────────────────────────────────────────

// LiveBrowserCapture's real WebSocket/canvas plumbing is irrelevant to the page logic;
// render a sentinel that exposes its props (so we can assert the right session
// was opened and trigger onCaptured).
vi.mock("@/components/LiveBrowserCapture", () => ({
  default: (props: { sessionId: string; targetUrl: string; onCaptured?: () => void }) => (
    <div data-testid="browser-view" data-session-id={props.sessionId} data-target-url={props.targetUrl}>
      <button data-testid="browser-capture" onClick={() => props.onCaptured?.()}>
        capture
      </button>
    </div>
  ),
}));

const toastSuccess = vi.fn();
const toastError = vi.fn();
vi.mock("sonner", () => ({
  toast: {
    success: (...a: unknown[]) => toastSuccess(...a),
    error: (...a: unknown[]) => toastError(...a),
  },
}));

const listSessionsSpy = vi.fn();
const portalCatalogSpy = vi.fn();
const revokeSessionSpy = vi.fn();
const transferSessionOwnerSpy = vi.fn();
const startSessionSpy = vi.fn();
const bindSessionAgentSpy = vi.fn();
const inheritSessionBindingsSpy = vi.fn();
const userSpy = vi.fn();

vi.mock("@/lib/api", () => {
  // Minimal stand-in for the real ApiError fields used by exact conflict matching.
  class ApiError extends Error {
    status: number;
    code: string;
    constructor(status: number, message = "api error", raw = "") {
      super(message);
      this.status = status;
      this.name = "ApiError";
      try {
        const body = JSON.parse(raw) as { code?: string; detail?: { error?: string } };
        this.code = body.code ?? body.detail?.error ?? "UNKNOWN_API_ERROR";
      } catch {
        this.code = "UNKNOWN_API_ERROR";
      }
    }
  }
  return {
    ApiError,
    api: {
      listSessions: () => listSessionsSpy(),
      portalCatalog: () => portalCatalogSpy(),
      revokeSession: (id: string) => revokeSessionSpy(id),
      transferSessionOwner: (id: string, owner: string) => transferSessionOwnerSpy(id, owner),
      startSession: (sys: string, url?: string, entity?: string | null) =>
        startSessionSpy(sys, url, entity),
      bindSessionAgent: (id: string, agent: string) => bindSessionAgentSpy(id, agent),
      inheritSessionBindings: (id: string, oldId: string) => inheritSessionBindingsSpy(id, oldId),
      user: () => userSpy(),
    },
  };
});

import SessionsV2 from "@/pages-next/Sessions";
import { ApiError } from "@/lib/api";

// ─── Fixtures ─────────────────────────────────────────────────────────────────

const PAST = "2000-01-01T00:00:00+00:00";

function activeSession(over: Record<string, unknown> = {}) {
  return {
    session_id: "sess_active",
    source_system: "bi_report",
    target_url: "https://bi.fptshop.com.vn",
    status: "active",
    expires_in_days: 30,
    capturer: "vendor.01",
    captured_at: "2026-06-01T00:00:00+00:00",
    bound_agents: ["An Quang"],
    ...over,
  };
}

function expiredSession(over: Record<string, unknown> = {}) {
  return {
    session_id: "sess_expired",
    source_system: "cqt_portal",
    target_url: "https://hoadondientu.gdt.gov.vn",
    status: "active",
    entity: "HNI",
    expires_in_days: -1,
    expires_at: PAST,
    bound_agents: [],
    ...over,
  };
}

function renderPage(entry = "/sessions") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={[entry]}>
          <LocationProbe />
          <Routes>
            <Route path="/sessions" element={<SessionsV2 />} />
            <Route path="/runs/:id" element={<div data-testid="page-run" />} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

function LocationProbe() {
  const loc = useLocation();
  return <div data-testid="loc-display">{loc.pathname}</div>;
}

beforeEach(() => {
  listSessionsSpy.mockReset();
  portalCatalogSpy.mockReset();
  revokeSessionSpy.mockReset();
  transferSessionOwnerSpy.mockReset();
  startSessionSpy.mockReset();
  bindSessionAgentSpy.mockReset();
  inheritSessionBindingsSpy.mockReset();
  inheritSessionBindingsSpy.mockResolvedValue({ status: "inherited" });
  userSpy.mockReset();
  toastSuccess.mockReset();
  toastError.mockReset();
  // default: non-admin, empty catalog → FALLBACK_SYSTEMS path
  userSpy.mockReturnValue({ name: "Test User", roles: [] });
  portalCatalogSpy.mockResolvedValue([]);
  // ensure a token is present for re-login token wiring
  window.localStorage.setItem("agentops.token", "tok_123");
});

// ─── Loading / empty / error branches ──────────────────────────────────────────

describe("Sessions — query states", () => {
  it("renders the empty state when there are no sessions", async () => {
    listSessionsSpy.mockResolvedValue([]);
    renderPage();
    expect(await screen.findByText(/No sessions yet/i)).toBeInTheDocument();
    // header + new-session action present
    expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
  });

  it("renders the empty state when every returned session is revoked", async () => {
    listSessionsSpy.mockResolvedValue([
      activeSession({ session_id: "revoked-1", status: "revoked" }),
      activeSession({ session_id: "revoked-2", status: "revoked" }),
    ]);
    renderPage();
    expect(await screen.findByText(/No sessions yet/i)).toBeInTheDocument();
    expect(screen.queryByText("BI Internal")).not.toBeInTheDocument();
  });

  it("renders an error state with a retry that refetches", async () => {
    listSessionsSpy.mockRejectedValueOnce(new Error("boom-network"));
    renderPage();
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    // Retry triggers another listSessions call (now resolving to empty).
    listSessionsSpy.mockResolvedValue([]);
    fireEvent.click(screen.getByRole("button", { name: /retry|try again|thử lại/i }));
    await waitFor(() => expect(listSessionsSpy).toHaveBeenCalledTimes(2));
  });
});

// ─── Tile rendering (resolveSystem / systemLabel / status) ─────────────────────

describe("Sessions — tile rendering", () => {
  it("renders an active session tile with system label, url, capturer and bound-agent chip", async () => {
    listSessionsSpy.mockResolvedValue([activeSession()]);
    renderPage();

    // resolveSystem maps bi_report → "BI Internal" (seeded i18n label). It renders
    // twice (as the tile name + in the meta row) when no explicit name is set.
    expect((await screen.findAllByText("BI Internal")).length).toBeGreaterThanOrEqual(1);
    // url link rendered
    const link = screen.getByRole("link", { name: /bi\.fptshop\.com\.vn/i });
    expect(link).toHaveAttribute("href", "https://bi.fptshop.com.vn");
    // capturer attribution + bound-agent chip
    expect(screen.getByText(/Captured by/i)).toBeInTheDocument();
    expect(screen.getByText("An Quang")).toBeInTheDocument();
    // active status badge text (days)
    expect(screen.getByText(/Ready/i)).toBeInTheDocument();
  });

  it("renders 'not yet bound' when a session has no bound agents", async () => {
    listSessionsSpy.mockResolvedValue([activeSession({ bound_agents: [] })]);
    renderPage();
    expect(await screen.findByText(/Not yet bound/i)).toBeInTheDocument();
  });

  it("renders the expiring-soon status when within 2 days", async () => {
    listSessionsSpy.mockResolvedValue([activeSession({ expires_in_days: 1 })]);
    renderPage();
    expect(await screen.findByText(/Expires in 1 day/i)).toBeInTheDocument();
  });

  it("renders an unknown-expiry warn badge for a captured session with no known expiry (bug 2.2 L2)", async () => {
    // No expires_at / expires_in_days → BE flags expiry_unknown; the tile must warn
    // (re-login recommended) instead of optimistically showing the active "Ready" badge.
    listSessionsSpy.mockResolvedValue([
      activeSession({ session_id: "sess_unknown", expires_in_days: undefined, expires_at: undefined, expiry_unknown: true }),
    ]);
    renderPage();
    expect(await screen.findByText(/Unknown expiry/i)).toBeInTheDocument();
    expect(screen.queryByText(/Ready/i)).not.toBeInTheDocument();
  });

  it("renders an expired tile with a re-login button (CQT via resolveSystem hint)", async () => {
    listSessionsSpy.mockResolvedValue([expiredSession()]);
    renderPage();
    // CQT session resolves to "Tax Portal" via the cqt/hoadondientu hint.
    expect(await screen.findByText("Tax Portal")).toBeInTheDocument();
    expect(screen.getByText(/Expired/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Re-login/i })).toBeInTheDocument();
  });

  it("hides revoked sessions from the list", async () => {
    listSessionsSpy.mockResolvedValue([
      activeSession({ session_id: "keep" }),
      activeSession({ session_id: "gone", status: "revoked", source_system: "einvoice" }),
    ]);
    renderPage();
    await screen.findAllByText("BI Internal");
    // the revoked einvoice tile must not render
    expect(screen.queryByText("E-Invoice")).not.toBeInTheDocument();
  });
});

// ─── Revoke / delete flows (ConfirmDialog → revokeMutation) ─────────────────────

describe("Sessions — revoke / delete", () => {
  it("revoking an active session opens the confirm dialog and calls revokeSession + success toast", async () => {
    listSessionsSpy.mockResolvedValue([activeSession()]);
    revokeSessionSpy.mockResolvedValue({ ok: true });
    renderPage();

    await screen.findAllByText("BI Internal");
    // active sessions use the X (revoke) icon button
    fireEvent.click(screen.getByRole("button", { name: /^Revoke$/i }));

    // ConfirmDialog opens with "revoke" wording (not "remove")
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Revoke this session/i)).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: /^Revoke$/i }));
    await waitFor(() => expect(revokeSessionSpy).toHaveBeenCalledWith("sess_active"));
    await waitFor(() => expect(toastSuccess).toHaveBeenCalled());
  });

  it("an expired session uses 'Remove' wording in the confirm dialog", async () => {
    listSessionsSpy.mockResolvedValue([expiredSession()]);
    revokeSessionSpy.mockResolvedValue({ ok: true });
    renderPage();

    await screen.findByText("Tax Portal");
    // expired tile shows a trash (Remove) icon button
    fireEvent.click(screen.getByRole("button", { name: /^Remove$/i }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Remove this expired session/i)).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: /^Remove$/i }));
    await waitFor(() => expect(revokeSessionSpy).toHaveBeenCalledWith("sess_expired"));
  });
});

// ─── Transfer ownership (admin-only) ────────────────────────────────────────────

describe("Sessions — transfer ownership", () => {
  it("shows the transfer button only for admins and runs the transfer mutation", async () => {
    userSpy.mockReturnValue({ name: "Admin", roles: ["platform.admin"] });
    listSessionsSpy.mockResolvedValue([activeSession()]);
    transferSessionOwnerSpy.mockResolvedValue({ new_owner: "vendor.02" });
    renderPage();

    await screen.findAllByText("BI Internal");
    fireEvent.click(screen.getByRole("button", { name: /Transfer owner/i }));

    // The transfer sheet input renders; submit is disabled until a value is typed.
    const input = await screen.findByLabelText(/New owner/i);
    const submit = screen.getByRole("button", { name: /^Transfer$/i });
    expect(submit).toBeDisabled();

    fireEvent.change(input, { target: { value: "vendor.02" } });
    expect(submit).not.toBeDisabled();
    fireEvent.click(submit);

    await waitFor(() =>
      expect(transferSessionOwnerSpy).toHaveBeenCalledWith("sess_active", "vendor.02"),
    );
    await waitFor(() => expect(toastSuccess).toHaveBeenCalled());
  });

  it("does NOT render the transfer button for non-admins", async () => {
    userSpy.mockReturnValue({ name: "User", roles: [] });
    listSessionsSpy.mockResolvedValue([activeSession()]);
    renderPage();
    await screen.findAllByText("BI Internal");
    expect(screen.queryByRole("button", { name: /Transfer owner/i })).not.toBeInTheDocument();
  });

  it("surfaces a toast.error when the transfer mutation fails", async () => {
    userSpy.mockReturnValue({ name: "Admin", roles: ["platform.admin"] });
    listSessionsSpy.mockResolvedValue([activeSession()]);
    transferSessionOwnerSpy.mockRejectedValue(new Error("transfer-denied"));
    renderPage();

    await screen.findAllByText("BI Internal");
    fireEvent.click(screen.getByRole("button", { name: /Transfer owner/i }));
    const input = await screen.findByLabelText(/New owner/i);
    fireEvent.change(input, { target: { value: "vendor.02" } });
    fireEvent.click(screen.getByRole("button", { name: /^Transfer$/i }));

    await waitFor(() => expect(toastError).toHaveBeenCalled());
  });
});

// ─── Re-login flow (expired → startSession → BrowserView) ────────────────────────

describe("Sessions — re-login", () => {
  it("re-login starts a fresh session and opens the BrowserView with the returned id", async () => {
    listSessionsSpy.mockResolvedValue([expiredSession()]);
    startSessionSpy.mockResolvedValue({
      session_id: "sess_new",
      target_url: "https://hoadondientu.gdt.gov.vn",
    });
    renderPage();

    await screen.findByText("Tax Portal");
    fireEvent.click(screen.getByRole("button", { name: /Re-login/i }));

    // startSession called with the resolved CQT system + its entity (HNI).
    await waitFor(() => expect(startSessionSpy).toHaveBeenCalled());
    const [sysKey, , entity] = startSessionSpy.mock.calls[0];
    expect(sysKey).toBe("cqt_portal");
    expect(entity).toBe("HNI");

    // BrowserView opens for the new session.
    const bv = await screen.findByTestId("browser-view");
    expect(bv).toHaveAttribute("data-session-id", "sess_new");
  });

  it("re-login shows an error toast when startSession returns no id", async () => {
    listSessionsSpy.mockResolvedValue([expiredSession()]);
    startSessionSpy.mockResolvedValue({}); // no session_id / key
    renderPage();

    await screen.findByText("Tax Portal");
    fireEvent.click(screen.getByRole("button", { name: /Re-login/i }));
    await waitFor(() => expect(toastError).toHaveBeenCalled());
    expect(screen.queryByTestId("browser-view")).not.toBeInTheDocument();
  });

  it("re-login shows an error toast when startSession rejects", async () => {
    listSessionsSpy.mockResolvedValue([expiredSession()]);
    startSessionSpy.mockRejectedValue(new Error("portal-down"));
    renderPage();

    await screen.findByText("Tax Portal");
    fireEvent.click(screen.getByRole("button", { name: /Re-login/i }));
    await waitFor(() => expect(toastError).toHaveBeenCalled());
  });

  it("capturing after a re-login supersedes the prior session (atomic, no separate revoke) and shows a success toast", async () => {
    listSessionsSpy.mockResolvedValue([expiredSession()]);
    startSessionSpy.mockResolvedValue({ session_id: "sess_new", target_url: "https://x" });
    revokeSessionSpy.mockResolvedValue({ ok: true });
    renderPage();

    await screen.findByText("Tax Portal");
    fireEvent.click(screen.getByRole("button", { name: /Re-login/i }));
    const capture = await screen.findByTestId("browser-capture");
    fireEvent.click(capture);

    // R-06: onCaptured calls inherit-from, which on the BE is now the ATOMIC supersede
    // (transfer bindings + carry name + revoke old, one txn). The FE therefore does NOT
    // issue a separate revokeSession for the prior id — that separate call used to race
    // the list refetch and leave a lingering tile that could spawn a duplicate successor.
    await waitFor(() => expect(inheritSessionBindingsSpy).toHaveBeenCalledWith("sess_new", "sess_expired"));
    await waitFor(() => expect(toastSuccess).toHaveBeenCalled());
    expect(revokeSessionSpy).not.toHaveBeenCalled();
    // BrowserView closes after capture.
    await waitFor(() => expect(screen.queryByTestId("browser-view")).not.toBeInTheDocument());
  });

  it("disables the re-login button while a re-login capture is in-flight (R-06 RC2)", async () => {
    listSessionsSpy.mockResolvedValue([expiredSession()]);
    startSessionSpy.mockResolvedValue({ session_id: "sess_new", target_url: "https://x" });
    renderPage();

    await screen.findByText("Tax Portal");
    fireEvent.click(screen.getByRole("button", { name: /Re-login/i }));
    // Capture sheet opened → the re-login is in-flight; the tile stays mounted behind it
    // (the sheet marks the background aria-hidden, so query with { hidden: true }).
    await screen.findByTestId("browser-view");
    // Guard against a second click spawning a duplicate successor.
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Re-login/i, hidden: true })).toBeDisabled(),
    );
  });

  it("a canonical 409 RESOURCE_CONFLICT from inherit-from quietly refetches without success/error toast (R-06)", async () => {
    listSessionsSpy.mockResolvedValue([expiredSession()]);
    startSessionSpy.mockResolvedValue({ session_id: "sess_new", target_url: "https://x" });
    // The backend already selected another successor and retired this losing NEW row.
    inheritSessionBindingsSpy.mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({
        type: "/problems/resource-conflict",
        title: "Resource conflict",
        status: 409,
        detail: "The original session was already superseded",
        instance: "/problem-instances/test",
        code: "RESOURCE_CONFLICT",
        category: "conflict",
        retryable: false,
        trace_id: "trace-test",
      })),
    );
    renderPage();

    await screen.findByText("Tax Portal");
    fireEvent.click(screen.getByRole("button", { name: /Re-login/i }));
    fireEvent.click(await screen.findByTestId("browser-capture"));

    await waitFor(() => expect(inheritSessionBindingsSpy).toHaveBeenCalledWith("sess_new", "sess_expired"));
    await waitFor(() => expect(screen.queryByTestId("browser-view")).not.toBeInTheDocument());
    expect(toastSuccess).not.toHaveBeenCalled();
    expect(toastError).not.toHaveBeenCalled();
  });
});

// ─── New session sheet (catalog-driven) ─────────────────────────────────────────

describe("Sessions — new session sheet", () => {
  it("opens the new-session sheet, picks an entity, and starts a session via the catalog", async () => {
    listSessionsSpy.mockResolvedValue([]);
    // catalog provides a CQT system with entities → drives catalogToSystem + entity buttons
    portalCatalogSpy.mockResolvedValue([
      { source_system: "cqt_portal", display_name: "Tax", login_url: "https://hoadondientu.gdt.gov.vn", entities: ["HNI", "HCM"] },
    ]);
    startSessionSpy.mockResolvedValue({ session_id: "sess_brand_new", target_url: "https://hoadondientu.gdt.gov.vn" });
    renderPage();

    await screen.findByText(/No sessions yet/i);
    fireEvent.click(screen.getByRole("button", { name: /New session/i }));

    // Entity buttons come from the catalog row's entities. Choose the second.
    const hcm = await screen.findByRole("button", { name: /Ho Chi Minh City/i });
    fireEvent.click(hcm);

    fireEvent.click(screen.getByRole("button", { name: /Open login window/i }));

    await waitFor(() => expect(startSessionSpy).toHaveBeenCalled());
    const [sysKey, , entity] = startSessionSpy.mock.calls[0];
    expect(sysKey).toBe("cqt_portal");
    expect(entity).toBe("HCM");

    // Sheet closes and BrowserView opens for the brand-new session.
    expect(await screen.findByTestId("browser-view")).toHaveAttribute(
      "data-session-id",
      "sess_brand_new",
    );
  });

  it("shows an error toast when the new-session start mutation fails", async () => {
    listSessionsSpy.mockResolvedValue([]);
    portalCatalogSpy.mockResolvedValue([
      { source_system: "bi_report", display_name: "BI", login_url: "https://bi.fptshop.com.vn", entities: [] },
    ]);
    startSessionSpy.mockRejectedValue(new Error("start-failed"));
    renderPage();

    await screen.findByText(/No sessions yet/i);
    fireEvent.click(screen.getByRole("button", { name: /New session/i }));
    fireEvent.click(await screen.findByRole("button", { name: /Open login window/i }));

    await waitFor(() => expect(toastError).toHaveBeenCalled());
  });
});

// ─── Bind-intent loop (from a failed run's "Tạo phiên mới") ─────────────────────

describe("Sessions — bind-intent (failed run → create session → auto-bind → return)", () => {
  const ENTRY =
    "/sessions?bind_agent=frt_sale_transaction_report&return=/runs/run_aa6e77467e3c403b";

  it("auto-opens the create sheet and shows the bind-intent banner", async () => {
    listSessionsSpy.mockResolvedValue([]);
    portalCatalogSpy.mockResolvedValue([
      { source_system: "bi_report", display_name: "BI", login_url: "https://bi.fptshop.com.vn", entities: [] },
    ]);
    renderPage(ENTRY);

    // Banner explains the new session will bind to the waiting step.
    expect(await screen.findByTestId("sessions-bind-intent-banner")).toBeInTheDocument();
    // The create sheet is open without a click (landed here to make a session).
    expect(await screen.findByRole("button", { name: /Open login window/i })).toBeInTheDocument();
  });

  it("binds the freshly captured session to the agent and returns to the run", async () => {
    listSessionsSpy.mockResolvedValue([]);
    portalCatalogSpy.mockResolvedValue([
      { source_system: "bi_report", display_name: "BI", login_url: "https://bi.fptshop.com.vn", entities: [] },
    ]);
    startSessionSpy.mockResolvedValue({ session_id: "sess_new", target_url: "https://bi.fptshop.com.vn" });
    bindSessionAgentSpy.mockResolvedValue({ status: "bound" });
    renderPage(ENTRY);

    // Open login → capture (mocked LiveBrowserCapture exposes a capture button).
    fireEvent.click(await screen.findByRole("button", { name: /Open login window/i }));
    fireEvent.click(await screen.findByTestId("browser-capture"));

    // The fresh session is bound to the waiting agent…
    await waitFor(() =>
      expect(bindSessionAgentSpy).toHaveBeenCalledWith("sess_new", "frt_sale_transaction_report"),
    );
    // …and the user is returned to the run to re-run.
    await waitFor(() =>
      expect(screen.getByTestId("loc-display")).toHaveTextContent("/runs/run_aa6e77467e3c403b"),
    );
  });
});
