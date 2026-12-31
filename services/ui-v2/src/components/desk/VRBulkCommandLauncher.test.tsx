import { createRef } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import { VRBulkCommandLauncher } from "./VRBulkCommandLauncher";

vi.mock("@/lib/session", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/session")>();
  return {
    ...actual,
    sendChat: vi.fn().mockResolvedValue(undefined),
  };
});

import { sendChat } from "@/lib/session";

const bots: BotBubble[] = [
  { id: "b1", name: "Alpha", kind: "chat", repo: "web", status: "working", sessions: [{ sessionId: "s1", status: "working", repo: "web" }] },
  { id: "b2", name: "OpsTerm", kind: "terminal", repo: "ops", status: "blocked", sessions: [{ sessionId: "s2", status: "blocked", repo: "ops" }] },
];

const tasks: BotTask[] = [
  { taskId: "t_fail", title: "Fix CI", spec: "fix", status: "failed", deps: [], result: null, runId: "r1" },
  { taskId: "t_q", title: "Build Release", spec: "build", status: "queued", deps: [], result: null, runId: "r1" },
];

const gates: PendingGate[] = [
  {
    gateId: "g1",
    runId: "r1",
    taskId: "t_fail",
    question: "Deploy prod?",
    options: ["approve", "reject"],
    createdAt: null,
    botId: "b1",
    botName: "Alpha",
  },
];

describe("VRBulkCommandLauncher", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.clearAllMocks();
  });

  it("shows live actionable badge when collapsed and triggers open callback", () => {
    const onToggleOpen = vi.fn();
    render(
      <VRBulkCommandLauncher
        open={false}
        onToggleOpen={onToggleOpen}
        onClose={vi.fn()}
        userKey="u@test.com"
        userName="Tester"
        uiOpacity={0.92}
        containerRef={createRef<HTMLDivElement>()}
        bots={bots}
        companyTasks={tasks}
        gates={gates}
        quickPrompts={[]}
        onResolveGate={vi.fn().mockResolvedValue(undefined)}
        onTaskAction={vi.fn().mockResolvedValue(undefined)}
        onDispatchTask={vi.fn().mockResolvedValue(undefined)}
        onSpawnActiveBotGrid={vi.fn()}
        onStartQuickFocus={vi.fn()}
        onAfterBulkAction={vi.fn()}
      />,
    );

    expect(screen.getByTestId("vr-bulk-launcher-badge").textContent).toBe("3");
    fireEvent.click(screen.getByRole("button", { name: /Lệnh nhanh/i }));
    expect(onToggleOpen).toHaveBeenCalledTimes(1);
  });

  it("executes bulk retry, requires inline gate confirmation, guards risky terminal commands, and dispatches bulk tasks", async () => {
    const onTaskAction = vi.fn().mockResolvedValue(undefined);
    const onResolveGate = vi.fn().mockResolvedValue(undefined);
    const onDispatchTask = vi.fn().mockResolvedValue(undefined);
    const onAfterBulkAction = vi.fn();

    render(
      <VRBulkCommandLauncher
        open
        onToggleOpen={vi.fn()}
        onClose={vi.fn()}
        userKey="u@test.com"
        userName="Tester"
        uiOpacity={0.92}
        containerRef={createRef<HTMLDivElement>()}
        bots={bots}
        companyTasks={tasks}
        gates={gates}
        quickPrompts={[{ id: "p1", label: "Check", prompt: "Status for {bot}" }]}
        onResolveGate={onResolveGate}
        onTaskAction={onTaskAction}
        onDispatchTask={onDispatchTask}
        onSpawnActiveBotGrid={vi.fn()}
        onStartQuickFocus={vi.fn()}
        onAfterBulkAction={onAfterBulkAction}
      />,
    );

    // Retry failed tasks in 1 click
    fireEvent.click(screen.getByTestId("vr-bulk-retry-failed"));
    await waitFor(() => expect(onTaskAction).toHaveBeenCalledWith("retry", tasks[0]));

    // Approve all gates requires inline confirmation
    fireEvent.click(screen.getByTestId("vr-bulk-approve-gates"));
    expect(screen.getByTestId("vr-bulk-confirm-banner")).toBeTruthy();
    expect(onResolveGate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("vr-bulk-confirm-yes"));
    await waitFor(() => expect(onResolveGate).toHaveBeenCalledWith(gates[0], "approve"));

    // Risky command targeting terminal agent triggers inline warning guard
    fireEvent.change(screen.getByTestId("vr-bulk-command-input"), { target: { value: "rm -rf /tmp/test" } });
    fireEvent.click(screen.getByTestId("vr-bulk-submit"));
    expect(screen.getByTestId("vr-bulk-risky-confirm")).toBeTruthy();
    expect(sendChat).not.toHaveBeenCalled();

    // Switch to bulk task dispatch mode and create tasks for both agents
    fireEvent.click(screen.getByTestId("vr-bulk-mode-task"));
    fireEvent.change(screen.getByTestId("vr-bulk-command-input"), { target: { value: "Audit {bot}" } });
    fireEvent.click(screen.getByTestId("vr-bulk-submit"));
    await waitFor(() => expect(onDispatchTask).toHaveBeenCalledTimes(2));
    expect(onDispatchTask).toHaveBeenCalledWith(expect.objectContaining({ botId: "b1", spec: "Audit Alpha" }));
    expect(onDispatchTask).toHaveBeenCalledWith(expect.objectContaining({ botId: "b2", spec: "Audit OpsTerm" }));
  });

  it("previews and applies smart batch auto-assignment and supports ranked recommendation dispatch", async () => {
    const richBots: BotBubble[] = [
      { id: "b_fe", name: "FE-Bot", kind: "chat", repo: "web-ui", status: "idle", sessions: [{ sessionId: "s_fe", status: "idle", repo: "web-ui" }] },
      { id: "b_be", name: "BE-Bot", kind: "chat", repo: "services/api", status: "idle", sessions: [{ sessionId: "s_be", status: "idle", repo: "services/api" }] },
      { id: "b_ops", name: "OpsTerm", kind: "terminal", repo: "infra-docker", status: "blocked", sessions: [{ sessionId: "s_ops", status: "blocked", repo: "infra-docker" }] },
    ];
    const richTasks: BotTask[] = [
      { taskId: "q_ui", title: "Fix React modal layout", spec: "Update Tailwind css button", status: "queued", deps: [], result: null, runId: "r1" },
      { taskId: "q_api", title: "Add FastAPI endpoint", spec: "REST json route", status: "queued", deps: [], result: null, runId: "r1" },
    ];
    const onTaskAction = vi.fn().mockResolvedValue(undefined);
    const onDispatchTask = vi.fn().mockResolvedValue(undefined);
    const onAfterBulkAction = vi.fn();

    render(
      <VRBulkCommandLauncher
        open
        onToggleOpen={vi.fn()}
        onClose={vi.fn()}
        userKey="u@test.com"
        userName="Tester"
        uiOpacity={0.92}
        containerRef={createRef<HTMLDivElement>()}
        bots={richBots}
        companyTasks={richTasks}
        gates={[]}
        quickPrompts={[]}
        onResolveGate={vi.fn().mockResolvedValue(undefined)}
        onTaskAction={onTaskAction}
        onDispatchTask={onDispatchTask}
        onSpawnActiveBotGrid={vi.fn()}
        onStartQuickFocus={vi.fn()}
        onAfterBulkAction={onAfterBulkAction}
      />,
    );

    // Open smart batch auto-assign preview plan
    fireEvent.click(screen.getByTestId("vr-bulk-auto-assign-queued"));
    expect(screen.getByTestId("vr-bulk-auto-plan")).toBeTruthy();
    expect(screen.getByTestId("vr-bulk-plan-row-q_ui").textContent).toContain("FE-Bot");
    expect(screen.getByTestId("vr-bulk-plan-row-q_api").textContent).toContain("BE-Bot");

    // Escape closes the preview plan cleanly
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("vr-bulk-auto-plan")).toBeNull());

    // Reopen and apply the smart assignment plan
    fireEvent.click(screen.getByTestId("vr-bulk-auto-assign-queued"));
    fireEvent.click(screen.getByTestId("vr-bulk-auto-plan-apply"));
    await waitFor(() => expect(onTaskAction).toHaveBeenCalledTimes(2));
    expect(onTaskAction).toHaveBeenCalledWith("force", expect.objectContaining({ taskId: "q_ui", botId: "b_fe" }));
    expect(onTaskAction).toHaveBeenCalledWith("force", expect.objectContaining({ taskId: "q_api", botId: "b_be" }));
    expect(screen.queryByTestId("vr-bulk-auto-plan")).toBeNull();

    // Switch to task mode to verify ranked recommendation panel + blocked warning + auto-pick + direct dispatch
    fireEvent.click(screen.getByTestId("vr-bulk-mode-task"));
    fireEvent.change(screen.getByTestId("vr-bulk-command-input"), { target: { value: "Update React UI navbar component" } });
    expect(screen.getByTestId("vr-bulk-smart-recommend")).toBeTruthy();
    expect(screen.getByTestId("vr-bulk-rec-b_fe").textContent).toContain("Chuyên môn");
    expect(screen.getByTestId("vr-bulk-rec-b_ops").textContent).toContain("Đang kẹt gate");

    // Auto-pick best narrows selection to top recommended bot
    fireEvent.click(screen.getByTestId("vr-bulk-rec-auto-best"));
    expect(screen.getByTestId("vr-bulk-rec-pick-b_fe").textContent).toContain("Đã chọn");

    // Direct 1-click dispatch sends straight to the recommended bot
    fireEvent.click(screen.getByTestId("vr-bulk-rec-dispatch-b_fe"));
    await waitFor(() => expect(onDispatchTask).toHaveBeenCalledTimes(1));
    expect(onDispatchTask).toHaveBeenCalledWith(expect.objectContaining({
      botId: "b_fe",
      spec: "Update React UI navbar component",
    }));
  });
});
