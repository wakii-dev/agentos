/**
 * T13 — Session naming + binding display
 * (spec: docs/specs/session-naming-and-binding-display.html, R-02/R-03/R-06)
 *
 * Covers:
 *  R-02  NewSessionSheet: "Session name" input appears prefilled with auto-name;
 *         user edits it; name sent with startSession.
 *  R-03  SessionTile: pencil button opens RenameSessionDialog; rename submits
 *         renameSession; list refreshed; blank name keeps submit disabled.
 *  R-06  SessionTile workflow chip display:
 *         - ≤3 workflows → chip list only (no +N pill)
 *         - >3 workflows → 3 chips + "+N" pill opens Popover listing the rest
 *         - 0 workflows + agents present → fallback chip agent ids
 *         - 0 workflows + 0 agents → "Not yet bound to an agent"
 *
 * Author: DiepPNNInside <dieppnn@fpt.com>
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  render, screen, waitFor, fireEvent, act,
} from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import enMessages from "@/i18n/en.json";

// ─── Mocks ───────────────────────────────────────────────────────────────────

vi.mock("@/components/LiveBrowserCapture", () => ({
  default: (props: { sessionId: string; targetUrl: string; onCaptured?: () => void }) => (
    <div data-testid="browser-view" data-session-id={props.sessionId}>
      <button data-testid="browser-capture" onClick={() => props.onCaptured?.()}>capture</button>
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
const startSessionSpy = vi.fn();
const revokeSessionSpy = vi.fn();
const renameSessionSpy = vi.fn();
const inheritSessionBindingsSpy = vi.fn();
const bindSessionAgentSpy = vi.fn();
const transferSessionOwnerSpy = vi.fn();
const userSpy = vi.fn();

vi.mock("@/lib/api", () => ({
  api: {
    listSessions: () => listSessionsSpy(),
    portalCatalog: () => portalCatalogSpy(),
    startSession: (sys: string, url?: string, entity?: string | null, name?: string) =>
      startSessionSpy(sys, url, entity, name),
    revokeSession: (id: string) => revokeSessionSpy(id),
    renameSession: (id: string, name: string) => renameSessionSpy(id, name),
    inheritSessionBindings: (id: string, old: string) => inheritSessionBindingsSpy(id, old),
    bindSessionAgent: (id: string, agent: string) => bindSessionAgentSpy(id, agent),
    transferSessionOwner: (id: string, owner: string) => transferSessionOwnerSpy(id, owner),
    user: () => userSpy(),
  },
}));

import SessionsV2 from "@/pages-next/Sessions";

// ─── Fixtures ─────────────────────────────────────────────────────────────────

function mkSession(over: Record<string, unknown> = {}) {
  return {
    session_id: "sess_t13",
    source_system: "bi_report",
    target_url: "https://bi.fptshop.com.vn",
    status: "active",
    name: "My Session",
    expires_in_days: 30,
    bound_agents: [],
    bound_workflows: [],
    bound_workflow_count: 0,
    ...over,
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

beforeEach(() => {
  listSessionsSpy.mockReset();
  portalCatalogSpy.mockReset().mockResolvedValue([]);
  startSessionSpy.mockReset();
  revokeSessionSpy.mockReset();
  renameSessionSpy.mockReset().mockResolvedValue({ status: "renamed", session_id: "sess_t13", name: "" });
  inheritSessionBindingsSpy.mockReset().mockResolvedValue({ status: "inherited" });
  bindSessionAgentSpy.mockReset();
  transferSessionOwnerSpy.mockReset();
  userSpy.mockReset().mockReturnValue({ name: "Test User", roles: [] });
  toastSuccess.mockReset();
  toastError.mockReset();
  window.localStorage.setItem("agentops.token", "tok_t13");
});

// ─── R-02: Session name field in NewSessionSheet ──────────────────────────────

describe("Sessions — R-02 session name field in create sheet", () => {
  it("shows a session name input prefilled with auto-name when sheet opens", async () => {
    listSessionsSpy.mockResolvedValue([]);
    portalCatalogSpy.mockResolvedValue([
      { source_system: "bi_report", display_name: "BI Internal",
        login_url: "https://bi.fptshop.com.vn", entities: [] },
    ]);
    renderPage();

    await screen.findByText(/No sessions yet/i);
    fireEvent.click(screen.getByRole("button", { name: /New session/i }));

    // The session name input should appear (optional field, R-02)
    const nameInput = await screen.findByLabelText(/Session name/i);
    expect(nameInput).toBeInTheDocument();
    // Prefilled with auto-name: should contain portal and dd/MM HH:mm-like timestamp
    const val = (nameInput as HTMLInputElement).value || (nameInput as HTMLInputElement).placeholder;
    expect(val).toBeTruthy();
    // BI Internal should appear in auto-name or placeholder
    expect(val.toLowerCase()).toMatch(/bi/i);
  });

  it("sends the user-typed name to startSession", async () => {
    listSessionsSpy.mockResolvedValue([]);
    portalCatalogSpy.mockResolvedValue([
      { source_system: "bi_report", display_name: "BI Internal",
        login_url: "https://bi.fptshop.com.vn", entities: [] },
    ]);
    startSessionSpy.mockResolvedValue({ session_id: "sess_new", target_url: "https://bi.fptshop.com.vn" });
    renderPage();

    await screen.findByText(/No sessions yet/i);
    fireEvent.click(screen.getByRole("button", { name: /New session/i }));

    const nameInput = await screen.findByLabelText(/Session name/i);
    fireEvent.change(nameInput, { target: { value: "My Custom Name" } });

    fireEvent.click(screen.getByRole("button", { name: /Open login window/i }));

    await waitFor(() => expect(startSessionSpy).toHaveBeenCalled());
    const [, , , nameSent] = startSessionSpy.mock.calls[0];
    expect(nameSent).toBe("My Custom Name");
  });

  it("sends undefined name when input left as auto-name (empty custom input)", async () => {
    listSessionsSpy.mockResolvedValue([]);
    portalCatalogSpy.mockResolvedValue([
      { source_system: "bi_report", display_name: "BI Internal",
        login_url: "https://bi.fptshop.com.vn", entities: [] },
    ]);
    startSessionSpy.mockResolvedValue({ session_id: "sess_new", target_url: "https://bi.fptshop.com.vn" });
    renderPage();

    await screen.findByText(/No sessions yet/i);
    fireEvent.click(screen.getByRole("button", { name: /New session/i }));

    await screen.findByLabelText(/Session name/i);
    // Don't type anything — leave auto-name in place
    fireEvent.click(screen.getByRole("button", { name: /Open login window/i }));

    await waitFor(() => expect(startSessionSpy).toHaveBeenCalled());
    // name param should be undefined (BE will generate default name)
    const [, , , nameSent] = startSessionSpy.mock.calls[0];
    expect(nameSent).toBeUndefined();
  });
});

// ─── R-03: Rename session via pencil button + Sheet ──────────────────────────

describe("Sessions — R-03 rename via pencil button", () => {
  it("renders the pencil rename button on every session tile", async () => {
    listSessionsSpy.mockResolvedValue([mkSession()]);
    renderPage();

    await screen.findByText("My Session");
    const renameBtn = screen.getByRole("button", { name: /Rename/i });
    expect(renameBtn).toBeInTheDocument();
  });

  it("opens RenameSessionDialog (Sheet) with current name prefilled", async () => {
    listSessionsSpy.mockResolvedValue([mkSession({ name: "Old Name" })]);
    renderPage();

    await screen.findByText("Old Name");
    fireEvent.click(screen.getByRole("button", { name: /Rename/i }));

    const input = await screen.findByLabelText(/Session name/i);
    expect((input as HTMLInputElement).value).toBe("Old Name");
  });

  it("submit button disabled when name is blank", async () => {
    listSessionsSpy.mockResolvedValue([mkSession()]);
    renderPage();

    await screen.findByText("My Session");
    fireEvent.click(screen.getByRole("button", { name: /Rename/i }));

    const input = await screen.findByLabelText(/Session name/i);
    fireEvent.change(input, { target: { value: "" } });

    const saveBtn = screen.getByRole("button", { name: /Save/i });
    expect(saveBtn).toBeDisabled();
  });

  it("calls renameSession with new name and refreshes list", async () => {
    listSessionsSpy.mockResolvedValue([mkSession({ name: "Old Name" })]);
    renameSessionSpy.mockResolvedValue({ status: "renamed", session_id: "sess_t13", name: "New Name" });
    renderPage();

    await screen.findByText("Old Name");
    fireEvent.click(screen.getByRole("button", { name: /Rename/i }));

    const input = await screen.findByLabelText(/Session name/i);
    fireEvent.change(input, { target: { value: "New Name" } });

    const saveBtn = screen.getByRole("button", { name: /Save/i });
    expect(saveBtn).not.toBeDisabled();
    fireEvent.click(saveBtn);

    await waitFor(() => expect(renameSessionSpy).toHaveBeenCalledWith("sess_t13", "New Name"));
    await waitFor(() => expect(toastSuccess).toHaveBeenCalled());
    // Sheet closes → list refetch
    await waitFor(() => expect(listSessionsSpy).toHaveBeenCalledTimes(2));
  });
});

// ─── R-06: Workflow chip display ─────────────────────────────────────────────

describe("Sessions — R-06 workflow chip display", () => {
  it("shows 3 chips when there are exactly 3 bound workflows (no +N)", async () => {
    const wfs = [
      { workflow_id: "wf1", name: "Alpha" },
      { workflow_id: "wf2", name: "Beta" },
      { workflow_id: "wf3", name: "Gamma" },
    ];
    listSessionsSpy.mockResolvedValue([mkSession({ bound_workflows: wfs, bound_workflow_count: 3 })]);
    renderPage();

    await screen.findByText("Alpha");
    expect(screen.getByText("Beta")).toBeInTheDocument();
    expect(screen.getByText("Gamma")).toBeInTheDocument();
    // No +N pill (≤3)
    expect(screen.queryByText(/^\+\d/)).not.toBeInTheDocument();
  });

  it("shows 3 chips + '+N' pill when there are 5 bound workflows", async () => {
    const wfs = Array.from({ length: 5 }, (_, i) => ({
      workflow_id: `wf${i}`, name: `Workflow ${i + 1}`,
    }));
    listSessionsSpy.mockResolvedValue([mkSession({ bound_workflows: wfs, bound_workflow_count: 5 })]);
    renderPage();

    await screen.findByText("Workflow 1");
    expect(screen.getByText("Workflow 2")).toBeInTheDocument();
    expect(screen.getByText("Workflow 3")).toBeInTheDocument();
    // 4th and 5th should NOT be visible initially
    expect(screen.queryByText("Workflow 4")).not.toBeInTheDocument();
    // +2 pill present
    expect(screen.getByText("+2")).toBeInTheDocument();
  });

  it("opens Popover with remaining workflows on '+N' click", async () => {
    const wfs = Array.from({ length: 5 }, (_, i) => ({
      workflow_id: `wf${i}`, name: `Flow ${i + 1}`,
    }));
    listSessionsSpy.mockResolvedValue([mkSession({ bound_workflows: wfs, bound_workflow_count: 5 })]);
    renderPage();

    await screen.findByText("Flow 1");
    const pill = screen.getByText("+2");
    fireEvent.click(pill);

    // Popover should show Flow 4 and Flow 5 (the overflow)
    await waitFor(() => expect(screen.getByText("Flow 4")).toBeInTheDocument());
    expect(screen.getByText("Flow 5")).toBeInTheDocument();
    // And a "used by N workflow(s)" label
    expect(screen.getByText(/Used by 5 workflow/i)).toBeInTheDocument();
  });

  it("falls back to bound_agents chips when bound_workflows is empty", async () => {
    listSessionsSpy.mockResolvedValue([
      mkSession({ bound_workflows: [], bound_workflow_count: 0, bound_agents: ["agent_x", "agent_y"] }),
    ]);
    renderPage();

    await screen.findByText("My Session");
    expect(screen.getByText("agent_x")).toBeInTheDocument();
    expect(screen.getByText("agent_y")).toBeInTheDocument();
  });

  it("shows 'Not yet bound' when both workflows and agents are empty", async () => {
    listSessionsSpy.mockResolvedValue([
      mkSession({ bound_workflows: [], bound_workflow_count: 0, bound_agents: [] }),
    ]);
    renderPage();

    await screen.findByText("My Session");
    expect(screen.getByText(/Not yet bound/i)).toBeInTheDocument();
  });

  it("Popover is accessible by keyboard (focus)", async () => {
    const wfs = Array.from({ length: 4 }, (_, i) => ({
      workflow_id: `wfk${i}`, name: `KbFlow ${i + 1}`,
    }));
    listSessionsSpy.mockResolvedValue([mkSession({ bound_workflows: wfs, bound_workflow_count: 4 })]);
    renderPage();

    await screen.findByText("KbFlow 1");
    const pill = screen.getByRole("button", { name: /Show.*more workflows/i });
    expect(pill).toBeInTheDocument();
    // Focus the pill (keyboard access)
    act(() => pill.focus());
    expect(document.activeElement).toBe(pill);
  });
});
