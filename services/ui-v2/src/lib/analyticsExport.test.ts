// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  buildAnalyticsCsv,
  exportAnalyticsCsv,
  exportAnalyticsPdf,
  exportGateAuditPdf,
  type AnalyticsExportPayload,
} from "./analyticsExport";

function samplePayload(): AnalyticsExportPayload {
  return {
    generatedAt: new Date("2026-12-29T01:30:00.000Z"),
    bots: [],
    findings: [],
    phaseBreakdown: [
      { key: "b3_shape", total: 4, done: 2, running: 1, failed: 1 },
      { key: "b5_build", total: 3, done: 3, running: 0, failed: 0 },
    ],
    gateAudit: [
      {
        id: "dec-1",
        ticketId: "tk-101",
        ticketTitle: "OAuth Login",
        gateId: "gate-1",
        phase: "plan",
        action: "approve",
        decidedBy: "lead@example.com",
        note: "Approved plan, proceed",
        tsMs: Date.parse("2026-12-29T01:45:00.000Z"),
      },
    ],
    summary: {
      source: "orca",
      ts: 1735435800000,
      reposCount: 2,
      findingsCount: 1,
      webhooksActive: 2,
      fleet: {
        totalBots: 3,
        working: 2,
        waiting: 1,
        blocked: 0,
        idle: 0,
        done: 0,
      },
      tasks: {
        active: 2,
        queued: 3,
        completed: 10,
        failed: 1,
        cancelled: 0,
        total: 16,
        successRate: 91,
      },
      gates: { pending: 1, resolvedTotal: 5, unassigned: 0 },
      tickets: { total: 7, running: 2, escalated: 1, done: 4 },
      botBreakdown: [
        {
          id: "bot-alpha",
          name: "Alpha, Dev",
          repo: "org/app",
          kind: "opencode",
          status: "working",
          sessionsCount: 1,
          activeTasks: 2,
          queuedTasks: 1,
          completedTasks: 8,
          failedTasks: 0,
          pendingGates: 1,
        },
      ],
    },
    labels: {
      reportTitle: "Fleet Analytics & Operations Summary",
      generatedAt: "Exported at",
      sourceLabel: "Data source",
      totalBots: "Total bots",
      workingBots: "Working",
      waitingBots: "Awaiting gate",
      completionRate: "Task Completion Rate",
      taskDistTitle: "Task Activity Distribution",
      phaseChartTitle: "Live DAG Phase Breakdown",
      statusTitle: "Fleet & Queue Breakdown",
      pipelineTitle: "Tickets, Gates & Integrations",
      botBreakdownTitle: "Per-bot breakdown",
      taskActive: "Active",
      taskQueued: "Queued",
      taskDone: "Completed",
      taskFailed: "Failed",
      blocked: "Blocked",
      idleDone: "Done / Idle",
      findings: "Active watchdog alerts",
      ticketsRunning: "Running tickets",
      ticketsEscalated: "Escalated / failed tickets",
      ticketsDone: "Closed / completed tickets",
      webhooksActive: "Active webhooks",
      colBot: "Bot",
      colRepo: "Repo / Kind",
      colStatus: "Status",
      colActive: "Active",
      colQueue: "Queue",
      colDone: "Done",
      colFailed: "Failed",
      colGate: "Needs you (Gate)",
      phaseDone: "done",
      phaseRunning: "running",
      phaseFailed: "failed",
      noPhases: "No phases",
      noBots: "No bots",
    },
  };
}

describe("analyticsExport", () => {
  const origCreateObj = URL.createObjectURL;
  const origRevokeObj = URL.revokeObjectURL;

  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => "blob:mock-url");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  });

  afterEach(() => {
    URL.createObjectURL = origCreateObj;
    URL.revokeObjectURL = origRevokeObj;
    vi.restoreAllMocks();
  });

  it("builds UTF-8 BOM CSV with escaped values, phase breakdown, bot metrics, and gate audit rows", () => {
    const csv = buildAnalyticsCsv(samplePayload());
    expect(csv.startsWith("\uFEFF")).toBe(true);
    expect(csv).toContain("ORCA LIVE");
    expect(csv).toContain("Task Completion Rate,91%");
    expect(csv).toContain("b3_shape,4,2,1,1");
    expect(csv).toContain('bot-alpha,"Alpha, Dev",org/app,working,2,1,8,0,1');
    expect(csv).toContain('OAuth Login,gate-1,plan,approve,lead@example.com,"Approved plan, proceed",2026-12-29T01:45:00.000Z');
  });

  it("triggers CSV, analytics PDF, and standalone Gate Audit PDF downloads cleanly without popups", () => {
    const csvFile = exportAnalyticsCsv(samplePayload());
    const pdfFile = exportAnalyticsPdf(samplePayload());
    const auditPdfFile = exportGateAuditPdf(samplePayload().gateAudit ?? [], {
      generatedAt: new Date("2026-12-29T01:30:00.000Z"),
    });
    expect(csvFile).toMatch(/^agentos-analytics-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}\.csv$/);
    expect(pdfFile).toMatch(/^agentos-analytics-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}\.pdf$/);
    expect(auditPdfFile).toMatch(/^agentos-gate-audit-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}\.pdf$/);
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalledTimes(3);
    expect(URL.createObjectURL).toHaveBeenCalledTimes(3);
  });
});
