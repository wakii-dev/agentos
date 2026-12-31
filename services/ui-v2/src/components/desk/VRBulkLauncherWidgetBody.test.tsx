import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import { VRBulkLauncherWidgetBody } from "./VRBulkLauncherWidgetBody";

const mockBots: BotBubble[] = [
  { id: "b1", name: "Planner", role: "Lead", status: "working", kind: "chat", repo: "agentos" } as BotBubble,
  { id: "b2", name: "Coder", role: "Dev", status: "idle", kind: "chat", repo: "agentos" } as BotBubble,
];

const mockTasks: BotTask[] = [
  { taskId: "t1", title: "Build API", status: "failed", spec: "Build", deps: [], result: null, runId: "r1" } as BotTask,
  { taskId: "t2", title: "Write docs", status: "queued", spec: "Docs", deps: [], result: null, runId: "r1" } as BotTask,
];

const mockGates: PendingGate[] = [
  {
    gateId: "g1",
    runId: "r1",
    taskId: "t1",
    title: "Deploy Gate",
    question: "Approve deploy?",
    options: ["approve", "reject"],
    kind: "approval",
    createdAt: "2026-12-30T00:00:00Z",
    botId: "b1",
  } as unknown as PendingGate,
];

describe("VRBulkLauncherWidgetBody", () => {
  it("executes bulk approve gates, 2-step confirm reject, retry failed, and preset dispatch", async () => {
    const onResolveGate = vi.fn().mockResolvedValue(undefined);
    const onTaskAction = vi.fn().mockResolvedValue(undefined);
    const onDispatchTask = vi.fn().mockResolvedValue(undefined);
    const onAfterBulkAction = vi.fn();

    render(
      <VRBulkLauncherWidgetBody
        bots={mockBots}
        companyTasks={mockTasks}
        gates={mockGates}
        onResolveGate={onResolveGate}
        onTaskAction={onTaskAction}
        onDispatchTask={onDispatchTask}
        onAfterBulkAction={onAfterBulkAction}
      />,
    );

    // Approve gate
    fireEvent.click(screen.getByTestId("bulk-widget-approve-gates"));
    await waitFor(() => {
      expect(onResolveGate).toHaveBeenCalledWith(mockGates[0], "approve");
    });

    // Reject gate uses 2-step inline confirmation
    const rejectBtn = screen.getByTestId("bulk-widget-reject-gates");
    fireEvent.click(rejectBtn);
    expect(rejectBtn.textContent).toContain("Xác nhận từ chối?");
    expect(onResolveGate).toHaveBeenCalledTimes(1);
    fireEvent.click(rejectBtn);
    await waitFor(() => {
      expect(onResolveGate).toHaveBeenCalledWith(mockGates[0], "reject");
    });

    // Re-run failed tasks
    fireEvent.click(screen.getByTestId("bulk-widget-rerun-failed"));
    await waitFor(() => {
      expect(onTaskAction).toHaveBeenCalledWith("retry", mockTasks[0]);
    });

    // Preset dispatch only hits idle bot
    fireEvent.click(screen.getByTestId("bulk-widget-preset-idle"));
    fireEvent.change(screen.getByTestId("bulk-widget-command-input"), { target: { value: "Sync status" } });
    fireEvent.click(screen.getByTestId("bulk-widget-dispatch-btn"));
    await waitFor(() => {
      expect(onDispatchTask).toHaveBeenCalledTimes(1);
      expect(onDispatchTask).toHaveBeenCalledWith({
        botId: "b2",
        spec: "Sync status",
        title: "Sync status",
      });
    });

    // Bulk auto-assign queued tasks based on expertise and load
    fireEvent.click(screen.getByTestId("bulk-widget-auto-assign"));
    await waitFor(() => {
      expect(onTaskAction).toHaveBeenCalledWith(
        "force",
        expect.objectContaining({ taskId: "t2", botId: expect.any(String) }),
      );
    });

    expect(screen.getByTestId("bulk-widget-last-summary").textContent).toContain("1/1 OK");
  });
});
