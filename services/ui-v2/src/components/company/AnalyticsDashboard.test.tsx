// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AnalyticsDashboard } from "./AnalyticsDashboard";
import { setLocale } from "@/lib/i18n";

vi.mock("@/lib/session", () => ({
  fetchAnalyticsSummary: vi.fn(async () => ({
    source: "orca",
    ts: 1735435800000,
    reposCount: 1,
    findingsCount: 0,
    webhooksActive: 1,
    fleet: { totalBots: 1, working: 1, waiting: 0, blocked: 0, idle: 0, done: 0 },
    tasks: { total: 4, active: 1, queued: 0, completed: 3, failed: 0, cancelled: 0, successRate: 100 },
    gates: { pending: 0, resolvedTotal: 2, unassigned: 0 },
    tickets: { total: 2, running: 1, escalated: 0, done: 1 },
    botBreakdown: [
      {
        id: "bot-1",
        name: "Builder",
        repo: "org/repo",
        kind: "opencode",
        status: "working",
        sessionsCount: 1,
        activeTasks: 1,
        queuedTasks: 0,
        completedTasks: 3,
        failedTasks: 0,
        pendingGates: 0,
      },
    ],
  })),
  fetchTicketBoard: vi.fn(async () => [
    {
      id: "tk-1",
      orgId: "org-1",
      route: "quickfix",
      title: "Fix export",
      status: "running",
      boardStatus: "running",
      currentPhase: "b5_build",
      pendingGatesCount: 0,
      raiStatus: "ok",
      escalated: false,
      createdBy: "admin",
      createdAt: "2026-12-29T01:00:00Z",
      updatedAtMs: 1735435800000,
    },
  ]),
  fetchGateAudit: vi.fn(async () => ({
    pendingCount: 0,
    decisions: [
      {
        id: "dec-1",
        ticketId: "tk-1",
        ticketTitle: "Fix export",
        gateId: "gate-1",
        phase: "plan",
        action: "approve" as const,
        decidedBy: "admin@example.com",
        note: "Looks good",
        tsMs: Date.parse("2026-12-29T02:00:00Z"),
      },
    ],
  })),
}));

describe("AnalyticsDashboard export actions", () => {
  const origCreateObj = URL.createObjectURL;
  const origRevokeObj = URL.revokeObjectURL;

  beforeEach(() => {
    setLocale("en");
    URL.createObjectURL = vi.fn(() => "blob:analytics-report");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  });

  afterEach(() => {
    cleanup();
    URL.createObjectURL = origCreateObj;
    URL.revokeObjectURL = origRevokeObj;
    vi.restoreAllMocks();
  });

  it("renders CSV and PDF export buttons, Gate audit trail, and shows download confirmation notice", async () => {
    render(<AnalyticsDashboard orgId="org-1" />);
    const csvBtn = await screen.findByTestId("analytics-export-csv-btn");
    const pdfBtn = screen.getByTestId("analytics-export-pdf-btn");

    await waitFor(() => expect((csvBtn as HTMLButtonElement).disabled).toBe(false));
    expect(screen.queryByTestId("analytics-ai-usage-section")).toBeNull();
    expect(await screen.findByTestId("analytics-gate-audit-section")).toBeTruthy();
    expect(screen.getByTestId("analytics-gate-audit-section").textContent).toContain("admin@example.com");

    fireEvent.click(csvBtn);
    const notice = await screen.findByTestId("analytics-export-notice");
    expect(notice.textContent).toMatch(/\.csv/);

    fireEvent.click(pdfBtn);
    await waitFor(() => {
      expect(screen.getByTestId("analytics-export-notice").textContent).toMatch(/\.pdf/);
    });
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalledTimes(2);
  });
});
