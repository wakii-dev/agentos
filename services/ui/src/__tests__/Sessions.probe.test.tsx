/**
 * FE test — the per-tile portal probe (TD-0056 · retyped in MR !394 package 2B).
 *
 * The probe now returns the typed six-field `ProbeOutcome`, and the mutation lives in the
 * Sessions data adapter (TD-0069) instead of the presentational tile. Three verdict
 * branches, not two:
 *   alive   ⇒ success toast, no list invalidation needed;
 *   dead    ⇒ error toast + list invalidation (the server marked the row expired);
 *   unknown ⇒ error toast, NO success and NO status write — absence of proof is not
 *             proof of life (the pre-2B FE read `r.alive`, which the producer no longer
 *             emits, so every probe silently reported "dead").
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import enMessages from "@/i18n/en.json";
import { toast } from "sonner";
import type { ProbeOutcome } from "@/lib/sessionContracts";

vi.mock("@/components/LiveBrowserCapture", () => ({
  default: (props: { sessionId: string; onCaptured?: () => void }) => (
    <div data-testid="browser-view" data-session-id={props.sessionId} />
  ),
}));

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const listSessionsSpy = vi.fn();
const portalCatalogSpy = vi.fn();
const probeSessionSpy = vi.fn();
const userSpy = vi.fn();

vi.mock("@/lib/api", () => ({
  api: {
    listSessions: () => listSessionsSpy(),
    portalCatalog: () => portalCatalogSpy(),
    probeSession: (id: string) => probeSessionSpy(id),
    revokeSession: vi.fn(),
    startSession: vi.fn(),
    inheritSessionBindings: vi.fn(),
    bindSessionAgent: vi.fn(),
    transferSessionOwner: vi.fn(),
    renameSession: vi.fn(),
    getSessionRemediation: vi.fn(),
    applySessionRemediation: vi.fn(),
    user: () => userSpy(),
  },
}));

function outcome(over: Partial<ProbeOutcome> = {}): ProbeOutcome {
  return {
    session_key: "sess_active",
    status: "alive",
    reason: "VERIFIED",
    checked_at: "2026-07-26T09:00:00+00:00",
    target_source: "catalog",
    evidence_kind: "success_pattern",
    ...over,
  };
}

function activeSession() {
  return {
    session_id: "sess_active",
    source_system: "bi_report",
    target_url: "https://bi.fptshop.com.vn",
    status: "captured",
    expires_in_days: 30,
    expires_at: new Date(Date.now() + 30 * 86400000).toISOString(),
    capturer: "vendor.01",
    bound_agents: [],
  };
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={["/sessions"]}>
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
  listSessionsSpy.mockReset().mockResolvedValue([activeSession()]);
  portalCatalogSpy.mockReset().mockResolvedValue([]);
  probeSessionSpy.mockReset();
  (toast.success as ReturnType<typeof vi.fn>).mockReset();
  (toast.error as ReturnType<typeof vi.fn>).mockReset();
  userSpy.mockReset().mockReturnValue({ name: "Test User", roles: [] });
  window.localStorage.setItem("agentops.token", "tok_123");
});

async function clickProbe() {
  await waitFor(() =>
    expect(screen.getByRole("button", { name: /Check portal status/i })).toBeInTheDocument(),
  );
  fireEvent.click(screen.getByRole("button", { name: /Check portal status/i }));
}

describe("Sessions — typed per-tile portal probe", () => {
  it("probes the session key on click and reports alive/VERIFIED as success", async () => {
    probeSessionSpy.mockResolvedValue(outcome());
    renderPage();
    await clickProbe();
    await waitFor(() => expect(probeSessionSpy).toHaveBeenCalledWith("sess_active"));
    await waitFor(() => expect(toast.success).toHaveBeenCalledTimes(1));
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("reports a dead verdict as an error with the typed reason", async () => {
    probeSessionSpy.mockResolvedValue(outcome({ status: "dead", reason: "EXPIRED", evidence_kind: "metadata" }));
    renderPage();
    await clickProbe();
    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(1));
    expect(toast.success).not.toHaveBeenCalled();
    const [message, options] = (toast.error as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(String(message)).toMatch(/dead at the portal/i);
    expect(String((options as { description?: string })?.description)).toMatch(/expired/i);
  });

  it("NEVER reports an unknown verdict as success (the old `alive` boolean could not express it)", async () => {
    probeSessionSpy.mockResolvedValue(
      outcome({ status: "unknown", reason: "PROBE_UNAVAILABLE", evidence_kind: "infra" }),
    );
    renderPage();
    await clickProbe();
    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(1));
    expect(toast.success).not.toHaveBeenCalled();
    const [message, options] = (toast.error as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(String(message)).toMatch(/Couldn't verify/i);
    expect(String((options as { description?: string })?.description)).toMatch(/checker is busy/i);
  });

  it("shows an error toast when the probe request itself fails", async () => {
    probeSessionSpy.mockRejectedValue(new Error("429"));
    renderPage();
    await clickProbe();
    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(1));
  });
});
