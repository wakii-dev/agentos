import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { BotBubble, BotTask } from "@/lib/companyTypes";
import type { TicketBoardRow, TicketTimelinePayload } from "@/lib/session";
import { TicketBoard } from "./TicketBoard";

const mockFetchTicketBoard = vi.fn<() => Promise<TicketBoardRow[]>>();
const mockFetchTicketTimeline = vi.fn<() => Promise<TicketTimelinePayload>>();
const mockFetchCompanyTasks = vi.fn<() => Promise<BotTask[]>>();
const mockForceDispatchTask = vi.fn<() => Promise<unknown>>();

const mockDecideTicketGate = vi.fn().mockResolvedValue({ ok: true, action: "approve", decidedBy: "dev@example.com" });
const mockRetryTicket = vi.fn().mockResolvedValue({ ok: true });
const mockUpdateTicketDag = vi.fn().mockResolvedValue({ ok: true, phases: [] });
const mockTriggerPeerReview = vi.fn().mockResolvedValue({
  ok: true,
  ticketId: "tk-ui",
  phaseKey: "impl",
  reviewer: "orca.reviewer",
  status: "passed",
  score: 95,
  criteria: [
    { name: "Syntax & Code Hygiene", status: "pass", score: 95, note: "Clean modular TypeScript" },
    { name: "Automated Test Coverage", status: "pass", score: 94, note: "Unit tests verified" },
  ],
  summary: "Bot Reviewer (orca.reviewer) đã thẩm định thành công phase impl với điểm đánh giá 95/100.",
  revision: {
    rev: 1,
    tsMs: Date.parse("2026-12-31T01:00:00Z"),
    actor: "orca.reviewer",
    planSummary: "Peer-reviewed plan",
    executionOutput: "Passed 95/100",
  },
  tsMs: Date.parse("2026-12-31T01:00:00Z"),
});
const mockFetchGateAudit = vi.fn().mockResolvedValue({
  pendingCount: 1,
  decisions: [
    {
      id: "dec-1",
      ticketId: "tk-ui",
      ticketTitle: "Refactor React UI layout",
      gateId: "gate-plan-1",
      phase: "plan",
      action: "approve",
      decidedBy: "dev@example.com",
      note: "Ship it",
      tsMs: Date.parse("2026-12-31T01:00:00Z"),
    },
  ],
});

vi.mock("@/lib/session", () => ({
  decideTicketGate: (...args: unknown[]) => mockDecideTicketGate(...args),
  fetchCompanyTasks: (...args: unknown[]) => mockFetchCompanyTasks(...(args as [])),
  fetchGateAudit: (...args: unknown[]) => mockFetchGateAudit(...args),
  fetchTicketBoard: (...args: unknown[]) => mockFetchTicketBoard(...(args as [])),
  fetchTicketTimeline: (...args: unknown[]) => mockFetchTicketTimeline(...(args as [])),
  forceDispatchTask: (...args: unknown[]) => mockForceDispatchTask(...(args as [])),
  retryTask: vi.fn(),
  retryTicket: (...args: unknown[]) => mockRetryTicket(...args),
  triggerPeerReview: (...args: unknown[]) => mockTriggerPeerReview(...args),
  updateTicketDag: (...args: unknown[]) => mockUpdateTicketDag(...args),
  syncTicketJiraStatus: vi.fn().mockResolvedValue({
    ok: true,
    jiraSync: { attempted: true, ok: true, statusLabel: "In Review", detail: "synced" },
  }),
  updateTicketDelivery: vi.fn().mockResolvedValue({ ok: true }),
}));

const BOTS: BotBubble[] = [
  {
    id: "bot-fe",
    name: "Frontend UI Bot",
    kind: "chat",
    repo: "services/ui-v2",
    status: "idle",
  },
  {
    id: "bot-be",
    name: "Backend API Bot",
    kind: "terminal",
    repo: "services/api",
    status: "working",
  },
];

const ROWS: TicketBoardRow[] = [
  {
    id: "tk-ui",
    orgId: "org-1",
    title: "Refactor React UI layout",
    route: "fullflow",
    status: "running",
    boardStatus: "running",
    currentPhase: "impl",
    pendingGatesCount: 0,
    raiStatus: "ok",
    escalated: false,
    createdBy: "dev@example.com",
    createdAt: "2026-12-31T00:00:00Z",
    updatedAtMs: 1700000000000,
    botId: "bot-fe",
    botName: "Frontend UI Bot",
  },
  {
    id: "tk-api",
    orgId: "org-1",
    title: "Fix FastAPI auth endpoint",
    route: "quickfix",
    status: "running",
    boardStatus: "running",
    currentPhase: "impl",
    pendingGatesCount: 0,
    raiStatus: "ok",
    escalated: false,
    createdBy: "dev@example.com",
    createdAt: "2026-12-31T00:00:00Z",
    updatedAtMs: 1700000000000,
    botId: "bot-be",
    botName: "Backend API Bot",
  },
];

const TIMELINE: TicketTimelinePayload = {
  ticket: {
    id: "tk-ui",
    org_id: "org-1",
    title: "Build React UI modal component",
    route: "fullflow",
    status: "running",
    repos: ["services/ui-v2"],
    created_by: "dev@example.com",
  },
  phases: [
    {
      key: "impl",
      title: "Implement React UI",
      kind: "code",
      checkpoint: false,
      approved: false,
      status: "ready",
      taskId: "task-ui-1",
      botId: "bot-be",
    },
  ],
  pendingGate: null,
  timeline: [],
};

const LIVE_TASKS: BotTask[] = [
  {
    taskId: "task-busy-1",
    botId: "bot-be",
    title: "Active API job",
    spec: "",
    status: "running",
    deps: [],
    result: null,
    runId: "run-1",
    createdAt: "2026-12-31T00:00:00Z",
  },
];

describe("TicketBoard upgrades", () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockFetchTicketBoard.mockReset().mockResolvedValue(ROWS);
    mockFetchTicketTimeline.mockReset().mockResolvedValue(TIMELINE);
    mockFetchCompanyTasks.mockReset().mockResolvedValue(LIVE_TASKS);
    mockForceDispatchTask.mockReset().mockResolvedValue({ ok: true });
    mockDecideTicketGate.mockClear();
    mockRetryTicket.mockClear();
    mockUpdateTicketDag.mockClear();
    mockTriggerPeerReview.mockClear();
    mockFetchGateAudit.mockClear();
  });

  it("opens BotWorkloadPanel with fetched live tasks and filters rows by domain", async () => {
    render(<TicketBoard orgId="org-1" bots={BOTS} />);

    await waitFor(() => {
      expect(screen.getByTestId("ticket-row-tk-ui")).toBeTruthy();
      expect(screen.getByTestId("ticket-row-tk-api")).toBeTruthy();
    });

    fireEvent.change(screen.getByTestId("board-domain-filter"), { target: { value: "frontend" } });
    expect(screen.getByTestId("ticket-row-tk-ui")).toBeTruthy();
    expect(screen.queryByTestId("ticket-row-tk-api")).toBeNull();

    fireEvent.click(screen.getByTestId("board-workload-btn"));
    expect(screen.getByTestId("bot-workload-modal")).toBeTruthy();
    expect(screen.getByTestId("bot-workload-row-bot-be")).toBeTruthy();
    expect(screen.getByTestId("bot-workload-row-bot-be").textContent).toContain("1 đang chạy");
  });

  it("offers 1-click smart auto-assign on queued phase using best matching bot", async () => {
    render(<TicketBoard orgId="org-1" bots={BOTS} />);

    await waitFor(() => {
      expect(screen.getByTestId("phase-smart-assign-impl")).toBeTruthy();
    });

    const smartBtn = screen.getByTestId("phase-smart-assign-impl");
    expect(smartBtn.textContent).toContain("Frontend UI Bot");

    fireEvent.click(smartBtn);
    await waitFor(() => {
      expect(mockForceDispatchTask).toHaveBeenCalledWith("task-ui-1", "bot-fe");
    });
  });

  it("supports keyboard-first triage shortcuts (j/k, /, r, a)", async () => {
    mockFetchTicketTimeline.mockResolvedValue({
      ...TIMELINE,
      pendingGate: {
        gateId: "gate-plan-1",
        phase: "plan",
        title: "Approve execution plan",
        kind: "plan_gate",
      },
    });

    render(<TicketBoard orgId="org-1" bots={BOTS} />);

    await waitFor(() => {
      expect(screen.getByTestId("ticket-row-tk-ui")).toBeTruthy();
      expect(screen.getByTestId("pending-gate-card")).toBeTruthy();
    });

    fireEvent.keyDown(window, { key: "j" });
    await waitFor(() => {
      expect(screen.getByTestId("ticket-row-tk-api").className).toContain("border-l-cyan-400");
    });

    fireEvent.keyDown(window, { key: "k" });
    await waitFor(() => {
      expect(screen.getByTestId("ticket-row-tk-ui").className).toContain("border-l-cyan-400");
    });

    fireEvent.keyDown(window, { key: "/" });
    expect(document.activeElement).toBe(screen.getByTestId("board-search"));
    (document.activeElement as HTMLElement)?.blur();

    fireEvent.keyDown(window, { key: "r" });
    expect(document.activeElement).toBe(screen.getByTestId("gate-note-input"));
    (document.activeElement as HTMLElement)?.blur();

    fireEvent.keyDown(window, { key: "a" });
    await waitFor(() => {
      expect(mockDecideTicketGate).toHaveBeenCalledWith("tk-ui", {
        phase: "plan",
        action: "approve",
        note: undefined,
      });
    });
  });

  it("renders Orca plan/output/risks inside Pending Gate and exports Gate Audit PDF", async () => {
    const origCreate = URL.createObjectURL;
    const origRevoke = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => "blob:audit-pdf");
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);

    mockFetchTicketTimeline.mockResolvedValue({
      ...TIMELINE,
      pendingGate: {
        gateId: "gate-plan-1",
        phase: "impl",
        title: "Review Orca plan",
        kind: "plan_gate",
        planSummary: "Step 1: Refactor state\nStep 2: Verify tests",
        executionOutput: "Updated component contract",
        riskNotes: "Check keyboard shortcuts",
      },
    });

    try {
      render(<TicketBoard orgId="org-1" bots={BOTS} />);

      expect(await screen.findByTestId("gate-plan-summary")).toBeTruthy();
      expect(screen.getByTestId("gate-plan-summary").textContent).toContain("Refactor state");
      expect(screen.getByTestId("gate-execution-output").textContent).toContain("Updated component contract");
      expect(screen.getByTestId("gate-risk-notes").textContent).toContain("Check keyboard shortcuts");
      expect(screen.queryByTestId("board-run-gemini-btn")).toBeNull();

      fireEvent.click(screen.getByTestId("board-export-audit-pdf-btn"));
      await waitFor(() => {
        expect(mockFetchGateAudit).toHaveBeenCalledTimes(1);
        expect(clickSpy).toHaveBeenCalledTimes(1);
      });
    } finally {
      URL.createObjectURL = origCreate;
      URL.revokeObjectURL = origRevoke;
      clickSpy.mockRestore();
    }
  });

  it("supports saved filter views, bulk actions bar, phase diff modal, and mobile Gate drawer", async () => {
    mockFetchTicketTimeline.mockResolvedValue({
      ...TIMELINE,
      phases: [
        {
          ...TIMELINE.phases[0],
          revisions: [
            {
              rev: 1,
              tsMs: Date.parse("2026-12-31T00:10:00Z"),
              actor: "orca.worker",
              planSummary: "Draft v1 plan",
              executionOutput: "Initial output",
              riskNotes: "Risk A",
            },
            {
              rev: 2,
              tsMs: Date.parse("2026-12-31T00:20:00Z"),
              actor: "orca.worker",
              feedback: "Tighten validation",
              planSummary: "Draft v2 plan with validation",
              executionOutput: "Updated output",
              riskNotes: "Risk B",
            },
          ],
        },
      ],
      pendingGate: {
        gateId: "gate-plan-1",
        phase: "impl",
        title: "Review Orca plan",
        kind: "plan_gate",
      },
    });

    render(<TicketBoard orgId="org-1" bots={BOTS} />);

    expect(await screen.findByTestId("ticket-row-tk-ui")).toBeTruthy();

    // Saved filter view flow
    fireEvent.change(screen.getByTestId("board-search"), { target: { value: "Refactor" } });
    fireEvent.click(screen.getByTestId("board-save-view-toggle"));
    fireEvent.change(screen.getByTestId("board-save-view-input"), { target: { value: "UI Focus" } });
    fireEvent.click(screen.getByTestId("board-save-view-confirm"));
    expect(screen.getByTestId("board-saved-views-bar").textContent).toContain("UI Focus");

    // Clear search and test bulk selection + bulk retry action
    fireEvent.change(screen.getByTestId("board-search"), { target: { value: "" } });
    fireEvent.click(screen.getByTestId("bulk-select-all"));
    expect(await screen.findByTestId("board-bulk-bar")).toBeTruthy();
    fireEvent.click(screen.getByTestId("bulk-retry-btn"));
    await waitFor(() => {
      expect(mockRetryTicket).toHaveBeenCalledTimes(2);
      expect(screen.queryByTestId("board-bulk-bar")).toBeNull();
    });

    // Phase revision diff modal
    fireEvent.click(screen.getByTestId("phase-diff-btn-impl"));
    expect(await screen.findByTestId("phase-diff-modal")).toBeTruthy();
    expect(screen.getByTestId("phase-diff-modal").textContent).toContain("Draft v2 plan with validation");

    // Mobile Gate approval drawer
    fireEvent.click(screen.getByTestId("mobile-gate-pill"));
    expect(await screen.findByTestId("mobile-gate-drawer")).toBeTruthy();
  });

  it("triggers automated multi-agent peer review and displays score and criteria card", async () => {
    render(<TicketBoard orgId="org-1" bots={BOTS} />);

    const reviewBtn = await screen.findByTestId("phase-peer-review-impl");
    fireEvent.click(reviewBtn);

    await waitFor(() => {
      expect(mockTriggerPeerReview).toHaveBeenCalledWith("tk-ui", {
        phase: "impl",
        reviewer: "orca.reviewer",
      });
    });

    const card = await screen.findByTestId("board-peer-review-card");
    expect(card.textContent).toContain("orca.reviewer");
    expect(card.textContent).toContain("95/100");
    expect(card.textContent).toContain("Syntax & Code Hygiene");
  });
});
