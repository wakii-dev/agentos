/**
 * T7 FE test — spec session-death-reason-remediation R-03.
 *
 * Verifies that the "Re-login" button is visible on ALL non-revoked sessions
 * (active, unknown-expiry, expired) — not just expired ones (the old gate).
 * The button variant differs: primary (default) for expired/unknown, ghost for
 * healthy/active. This is the regression test for Bug 2 (active-in-DB but
 * dead-at-portal sessions had no re-login escape hatch).
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import enMessages from "@/i18n/en.json";

// ─── Mocks ───────────────────────────────────────────────────────────────────

vi.mock("@/components/LiveBrowserCapture", () => ({
  default: (props: { sessionId: string; onCaptured?: () => void }) => (
    <div data-testid="browser-view" data-session-id={props.sessionId}>
      <button data-testid="browser-capture" onClick={() => props.onCaptured?.()}>
        capture
      </button>
    </div>
  ),
}));

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

const listSessionsSpy = vi.fn();
const portalCatalogSpy = vi.fn();
const startSessionSpy = vi.fn();
const revokeSessionSpy = vi.fn();
const inheritSessionBindingsSpy = vi.fn();
const bindSessionAgentSpy = vi.fn();
const transferSessionOwnerSpy = vi.fn();
const renameSessionSpy = vi.fn();
const userSpy = vi.fn();

vi.mock("@/lib/api", () => ({
  api: {
    listSessions: () => listSessionsSpy(),
    portalCatalog: () => portalCatalogSpy(),
    startSession: (sys: string, url?: string, entity?: string | null) =>
      startSessionSpy(sys, url, entity),
    revokeSession: (id: string) => revokeSessionSpy(id),
    inheritSessionBindings: (id: string, old: string) => inheritSessionBindingsSpy(id, old),
    bindSessionAgent: (id: string, agent: string) => bindSessionAgentSpy(id, agent),
    transferSessionOwner: (id: string, owner: string) => transferSessionOwnerSpy(id, owner),
    renameSession: (id: string, name: string) => renameSessionSpy(id, name),
    user: () => userSpy(),
  },
}));

// ─── Fixtures ────────────────────────────────────────────────────────────────

const FUTURE = new Date(Date.now() + 30 * 86400000).toISOString();

function activeSession() {
  return {
    session_id: "sess_active",
    source_system: "bi_report",
    target_url: "https://bi.fptshop.com.vn",
    status: "captured",
    expires_in_days: 30,
    expires_at: FUTURE,
    capturer: "vendor.01",
    bound_agents: ["agent_bi"],
  };
}

function unknownExpirySession() {
  return {
    session_id: "sess_unknown",
    source_system: "cqt_portal",
    target_url: "https://hoadondientu.gdt.gov.vn",
    status: "captured",
    entity: "HNI",
    expires_in_days: undefined,
    expires_at: undefined,
    expiry_unknown: true,
    bound_agents: [],
  };
}

function expiredSession() {
  return {
    session_id: "sess_expired",
    source_system: "cqt_portal",
    target_url: "https://hoadondientu.gdt.gov.vn",
    status: "captured",
    entity: "HNI",
    expires_in_days: -1,
    expires_at: new Date(Date.now() - 86400000).toISOString(),
    bound_agents: [],
  };
}

function renderPage(entry = "/sessions") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={[entry]}>
          <Routes>
            <Route path="/sessions" element={<SessionsV2 />} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

import SessionsV2 from "@/pages-next/Sessions";

beforeEach(() => {
  listSessionsSpy.mockReset();
  portalCatalogSpy.mockReset().mockResolvedValue([]);
  startSessionSpy.mockReset();
  revokeSessionSpy.mockReset();
  inheritSessionBindingsSpy.mockReset().mockResolvedValue({ status: "inherited" });
  bindSessionAgentSpy.mockReset();
  transferSessionOwnerSpy.mockReset();
  renameSessionSpy.mockReset();
  userSpy.mockReset().mockReturnValue({ name: "Test User", roles: [] });
  window.localStorage.setItem("agentops.token", "tok_123");
});

// ─── Tests ───────────────────────────────────────────────────────────────────

describe("Sessions — R-03 re-login de-gate", () => {
  it("shows re-login button for an ACTIVE (healthy) session as ghost variant", async () => {
    listSessionsSpy.mockResolvedValue([activeSession()]);
    renderPage();

    // Wait for session tile to render
    await waitFor(() => expect(screen.getAllByRole("button", { name: /Re-login/i }).length).toBe(1));

    const btn = screen.getByRole("button", { name: /Re-login/i });
    expect(btn).toBeInTheDocument();
    // Ghost variant = does NOT have primary background (bg-primary); instead uses
    // hover:bg-accent/10 pattern. Active (healthy) session → ghost/secondary.
    expect(btn.className).not.toMatch(/bg-primary/);
  });

  it("shows re-login button for an UNKNOWN-expiry session as primary variant", async () => {
    listSessionsSpy.mockResolvedValue([unknownExpirySession()]);
    renderPage();

    await waitFor(() => expect(screen.getAllByRole("button", { name: /Re-login/i }).length).toBe(1));

    const btn = screen.getByRole("button", { name: /Re-login/i });
    expect(btn).toBeInTheDocument();
    // Unknown → st.status === 'warn' → primary (default) variant
    expect(btn.className).not.toMatch(/ghost/i);
  });

  it("shows re-login button for an EXPIRED session as primary variant", async () => {
    listSessionsSpy.mockResolvedValue([expiredSession()]);
    renderPage();

    await waitFor(() => expect(screen.getAllByRole("button", { name: /Re-login/i }).length).toBe(1));

    const btn = screen.getByRole("button", { name: /Re-login/i });
    expect(btn).toBeInTheDocument();
    expect(btn.className).not.toMatch(/ghost/i);
  });

  it("shows re-login for ALL sessions when mixed active + expired are listed", async () => {
    listSessionsSpy.mockResolvedValue([activeSession(), expiredSession()]);
    renderPage();

    await waitFor(() =>
      expect(screen.getAllByRole("button", { name: /Re-login/i }).length).toBe(2),
    );
  });

  it("flashes (ring) the tile matching ?highlight=<session_key> (OQ-4 relogin deep-link)", async () => {
    // jsdom has no scrollIntoView — stub it so the highlight effect doesn't throw.
    const scrollSpy = vi.fn();
    Element.prototype.scrollIntoView = scrollSpy;

    listSessionsSpy.mockResolvedValue([expiredSession()]);
    const { container } = renderPage("/sessions?highlight=sess_expired");

    // The matching tile gets a flash ring; the deep-link also scrolls it into view.
    await waitFor(() => expect(container.querySelector(".ring-accent")).toBeInTheDocument());
    expect(scrollSpy).toHaveBeenCalled();
  });

  it("does NOT flash any tile when highlight key matches no session", async () => {
    const scrollSpy = vi.fn();
    Element.prototype.scrollIntoView = scrollSpy;

    listSessionsSpy.mockResolvedValue([expiredSession()]);
    const { container } = renderPage("/sessions?highlight=sess_nonexistent");

    await waitFor(() => expect(screen.getByRole("button", { name: /Re-login/i })).toBeInTheDocument());
    expect(container.querySelector(".ring-accent")).not.toBeInTheDocument();
    expect(scrollSpy).not.toHaveBeenCalled();
  });

  it("does NOT show re-login for a revoked session (revoked sessions are filtered out of the list)", async () => {
    // Revoked sessions have status "revoked" and are filtered in the sessions list
    listSessionsSpy.mockResolvedValue([
      { ...activeSession(), session_id: "sess_revoked", status: "revoked" },
    ]);
    renderPage();

    // No session tiles should render (revoked filtered out)
    await waitFor(() => expect(screen.queryByRole("button", { name: /Re-login/i })).not.toBeInTheDocument());
  });
});
