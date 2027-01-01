import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { BotBubble, BotTask } from "@/lib/companyTypes";
import type { TicketBoardRow, TicketTimelinePayload } from "@/lib/session";
import { TicketBoard } from "./TicketBoard";

const mockFetchTicketBoard = vi.fn<() => Promise<TicketBoardRow[]>>();
const mockFetchTicketTimeline = vi.fn<() => Promise<TicketTimelinePayload>>();
const mockFetchCompanyTasks = vi.fn<() => Promise<BotTask[]>>();
const mockForceDispatchTask = vi.fn<() => Promise<unknown>>();

vi.mock("@/lib/session", () => ({
  decideTicketGate: vi.fn(),
  fetchCompanyTasks: (...args: unknown[]) => mockFetchCompanyTasks(...(args as [])),
  fetchTicketBoard: (...args: unknown[]) => mockFetchTicketBoard(...(args as [])),
  fetchTicketTimeline: (...args: unknown[]) => mockFetchTicketTimeline(...(args as [])),
  forceDispatchTask: (...args: unknown[]) => mockForceDispatchTask(...(args as [])),
  retryTask: vi.fn(),
  retryTicket: vi.fn(),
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
});
