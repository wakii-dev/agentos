import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import { VRDeskOSWorkspace, type VRDeskOSWorkspaceProps } from "./VRDeskOSWorkspace";
import type { BaDevMessage } from "./vrBaDevSync";
import { saveTaskChatPanels, type TaskChatPanelItem } from "./vrTaskChatGrid";

const launchBotMock = vi.hoisted(() => vi.fn(async () => ({ id: "sess-new-77", orcaSessionId: "sess-new-77" })));

vi.mock("@/lib/session", () => ({
  launchBot: launchBotMock,
}));

vi.mock("./VRBaDevChatWidgetBody", () => ({
  VRBaDevChatWidgetBody: ({
    defaultTitle,
    defaultJiraKey,
    externalPrefill,
    onForwardToAi,
  }: {
    defaultTitle?: string;
    defaultJiraKey?: string;
    externalPrefill?: { body: string; kind: string; optionA?: string } | null;
    onForwardToAi?: (prompt: string) => void;
  }) => (
    <div data-testid="mock-badev-body">
      <span>{`${defaultJiraKey ?? ""}:${defaultTitle ?? ""}`}</span>
      {externalPrefill && (
        <span data-testid="mock-badev-prefill">{`${externalPrefill.kind}:${externalPrefill.body}`}</span>
      )}
      {onForwardToAi && (
        <button
          type="button"
          data-testid="mock-team-forward-ai"
          onClick={() => onForwardToAi("Chốt dùng VNPay QR v2")}
        >
          Chuyển AI
        </button>
      )}
    </div>
  ),
}));

vi.mock("./VRJiraSyncWidgetBody", () => ({
  VRJiraSyncWidgetBody: ({
    onSendIssueToCenter,
  }: {
    onSendIssueToCenter?: (prompt: string, issue: { key: string; summary: string }) => void;
  }) => (
    <button
      type="button"
      data-testid="mock-jira-open-issue"
      onClick={() => onSendIssueToCenter?.("prompt", { key: "PAY-42", summary: "Tối ưu thanh toán QR" })}
    >
      PAY-42
    </button>
  ),
}));

vi.mock("@/components/company/SessionPanel", () => ({
  SessionPanel: ({
    bot,
    activeSessionIdOverride,
    prefillText,
    gates = [],
    onForwardToTeam,
    onForwardGateToBa,
  }: {
    bot: BotBubble;
    activeSessionIdOverride?: string | null;
    prefillText?: string;
    gates?: PendingGate[];
    onForwardToTeam?: (payload: { kind: "chat" | "question"; body: string }) => void;
    onForwardGateToBa?: (gate: PendingGate) => void;
  }) => (
    <div data-testid="mock-session-panel">
      <span>{bot.name}</span>
      {activeSessionIdOverride && (
        <span data-testid="mock-session-id">{activeSessionIdOverride}</span>
      )}
      {prefillText && <span data-testid="mock-ai-prefill">{prefillText}</span>}
      {onForwardToTeam && (
        <button
          type="button"
          data-testid="mock-ai-forward-team"
          onClick={() => onForwardToTeam({ kind: "chat", body: "Báo cáo từ AI: API sẵn sàng" })}
        >
          Chuyển Team
        </button>
      )}
      {gates[0] && onForwardGateToBa && (
        <button
          type="button"
          data-testid="mock-gate-forward-ba"
          onClick={() => onForwardGateToBa(gates[0])}
        >
          Hỏi BA
        </button>
      )}
    </div>
  ),
}));

const sampleBot: BotBubble = {
  id: "bot-alpha",
  name: "Alpha Dev",
  kind: "chat",
  repo: "agentos",
  status: "working",
  sessions: [
    { sessionId: "sess-01", status: "working", repo: "agentos" },
    { sessionId: "sess-02", status: "idle", repo: "agentos" },
  ],
};

const sampleGate: PendingGate = {
  gateId: "gate-1",
  runId: "run-1",
  taskId: "task-1",
  question: "Duyệt deploy?",
  options: ["approve", "reject"],
  createdAt: null,
  botId: "bot-alpha",
  botName: "Alpha Dev",
};

const sampleTask: BotTask = {
  taskId: "task-1",
  title: "Fix webhook",
  spec: "Investigate webhook retry failure",
  status: "failed",
  deps: [],
  result: null,
  runId: "run-1",
};

function makeProps(overrides: Partial<VRDeskOSWorkspaceProps> = {}): VRDeskOSWorkspaceProps {
  return {
    userKey: "dev@example.com",
    displayUserName: "An",
    clockText: "09:30",
    bots: [sampleBot],
    gates: [sampleGate],
    companyTasks: [sampleTask],
    sentGateIds: new Set<string>(),
    gateDeliveries: {},
    sessionToBotId: new Map<string, string>(),
    onResolveGate: vi.fn(async () => {}),
    onOpenTicket: vi.fn(),
    todos: [{ id: "t1", text: "Review spec", done: false }],
    onAddTodo: vi.fn(),
    onToggleTodo: vi.fn(),
    onDeleteTodo: vi.fn(),
    onClearDoneTodos: vi.fn(),
    notes: "Ghi chú ca sáng",
    onChangeNotes: vi.fn(),
    timerSeconds: 1500,
    timerRunning: false,
    timerDurationMin: 25,
    onSelectTimerDuration: vi.fn(),
    onToggleTimer: vi.fn(),
    onResetTimer: vi.fn(),
    onOpenWidgetGallery: vi.fn(),
    onOpenBulkLauncher: vi.fn(),
    onOpenBriefing: vi.fn(),
    onOpenPalette: vi.fn(),
    onOpenDeskSettings: vi.fn(),
    onNotify: vi.fn(),
    ...overrides,
  };
}

function makePanel(n: number, overrides: Partial<TaskChatPanelItem> = {}): TaskChatPanelItem {
  return {
    id: `tc_${n}`,
    source: "firebase",
    title: `Task ${n}`,
    minimized: false,
    lastActiveAt: n * 1000,
    ...overrides,
  };
}

describe("VRDeskOSWorkspace", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("renders macOS Home screen Dock badges, hides 3D/2D switches, and opens a Jira issue straight into Work grid", () => {
    const props = makeProps({ initialScreen: "home" });
    render(<VRDeskOSWorkspace {...props} />);

    expect(screen.getByTestId("desk-os-home-screen")).toBeTruthy();
    expect(screen.getByTestId("desk-os-macos-dock")).toBeTruthy();
    expect(screen.queryByTestId("desk-os-switch-vr3d")).toBeNull();
    expect(screen.queryByTestId("desk-os-switch-2d")).toBeNull();
    expect(screen.getByTestId("desk-os-badge-app-gates").textContent).toBe("1");
    expect(screen.getByTestId("desk-os-badge-app-todo").textContent).toBe("1");
    expect(screen.getByTestId("desk-os-badge-app-briefing").textContent).toBe("1");

    fireEvent.click(screen.getByTestId("desk-os-app-widgets"));
    expect(props.onOpenWidgetGallery).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId("mock-jira-open-issue"));
    expect(screen.getByTestId("desk-os-chat-grid")).toBeTruthy();
    expect(screen.getByTestId("desk-os-panel-jira_PAY-42").getAttribute("data-col-span")).toBe("6");
  });

  it("supports macOS Home widget customization, resizing, and creating custom widgets", () => {
    render(<VRDeskOSWorkspace {...makeProps({ initialScreen: "home" })} />);

    // Enter edit mode, resize Jira widget to S, remove Notes widget
    fireEvent.click(screen.getByTestId("desk-os-home-edit-toggle"));
    fireEvent.click(screen.getByTestId("desk-os-widget-size-hw_jira-S"));
    expect(screen.getByTestId("desk-os-widget-hw_jira").getAttribute("data-widget-size")).toBe("S");

    fireEvent.click(screen.getByTestId("desk-os-widget-remove-hw_notes"));
    expect(screen.queryByTestId("desk-os-widget-hw_notes")).toBeNull();

    // Create and pin a custom metric widget directly from Home picker
    fireEvent.click(screen.getByTestId("desk-os-open-widget-picker"));
    expect(screen.getByTestId("desk-os-widget-picker")).toBeTruthy();
    fireEvent.click(screen.getByTestId("desk-os-custom-tab"));
    fireEvent.change(screen.getByTestId("desk-os-custom-title"), { target: { value: "PR Review" } });
    fireEvent.click(screen.getByTestId("desk-os-custom-submit"));

    const titleEl = screen.getByText("PR Review");
    const customCard = titleEl.closest("[data-testid^='desk-os-widget-']") as HTMLElement;
    expect(customCard).toBeTruthy();
    fireEvent.click(within(customCard).getByText("+ 1"));
    expect(within(customCard).getByText("1")).toBeTruthy();

    // Edit the custom widget from the Home card edit button
    const editBtn = within(customCard).getByTestId(/^desk-os-widget-edit-/);
    fireEvent.click(editBtn);
    fireEvent.change(screen.getByTestId("desk-os-custom-title"), { target: { value: "PR Review v2" } });
    fireEvent.change(screen.getByTestId("desk-os-custom-value"), { target: { value: "5" } });
    fireEvent.click(screen.getByTestId("desk-os-custom-submit"));

    const updatedTitle = screen.getByText("PR Review v2");
    const updatedCard = updatedTitle.closest("[data-testid^='desk-os-widget-']") as HTMLElement;
    expect(updatedCard).toBeTruthy();
    expect(within(updatedCard).getByText("5")).toBeTruthy();
  });

  it("renders safe Markdown preview for Quick Notes and supports write/preview toggle", () => {
    render(
      <VRDeskOSWorkspace
        {...makeProps({
          initialScreen: "home",
          notes: "# Kế hoạch ca\n- [x] Kiểm tra PR\n**Ưu tiên cao**",
        })}
      />,
    );

    fireEvent.click(screen.getByTestId("desk-os-notes-tab-preview"));
    const preview = screen.getByTestId("desk-os-notes-preview");
    expect(preview.textContent).toContain("Kế hoạch ca");
    expect(preview.textContent).toContain("Kiểm tra PR");
    expect(preview.querySelector("strong")?.textContent).toBe("Ưu tiên cao");
    expect(screen.getByTestId("desk-os-notes-copy")).toBeTruthy();
    expect(screen.getByTestId("desk-os-notes-export")).toBeTruthy();

    fireEvent.click(screen.getByTestId("desk-os-notes-tab-write"));
    expect(screen.getByTestId("desk-os-notes-textarea")).toBeTruthy();
  });

  it("reflows dynamic 1-4 layouts, minimizes to Messenger dock, restores, and toggles maximize", () => {
    saveTaskChatPanels("dev@example.com", [makePanel(1), makePanel(2), makePanel(3), makePanel(4)]);
    render(<VRDeskOSWorkspace {...makeProps()} />);

    const grid = screen.getByTestId("desk-os-chat-grid");
    expect(grid.getAttribute("data-layout-count")).toBe("4");
    expect(screen.getByTestId("desk-os-panel-tc_1").getAttribute("data-col-span")).toBe("2");
    expect(screen.getByTestId("desk-os-panel-tc_4").getAttribute("data-col-span")).toBe("6");

    // Minimize panel 4 -> reflows to 3 equal columns
    fireEvent.click(screen.getByTestId("desk-os-min-tc_4"));
    expect(screen.getByTestId("desk-os-chat-grid").getAttribute("data-layout-count")).toBe("3");
    expect(screen.getByTestId("desk-os-panel-tc_1").getAttribute("data-col-span")).toBe("2");
    expect(screen.getByTestId("desk-os-messenger-dock")).toBeTruthy();
    expect(screen.getByTestId("desk-os-bubble-tc_4")).toBeTruthy();

    // Maximize panel 1 temporarily -> expands to full 6 columns, toggle again restores 3
    fireEvent.click(screen.getByTestId("desk-os-max-tc_1"));
    expect(screen.getByTestId("desk-os-panel-tc_1").getAttribute("data-col-span")).toBe("6");
    expect(screen.queryByTestId("desk-os-panel-tc_2")).toBeNull();
    fireEvent.click(screen.getByTestId("desk-os-max-tc_1"));
    expect(screen.getByTestId("desk-os-panel-tc_2")).toBeTruthy();

    // Restore from Messenger bubble -> back to 4 (3+1)
    fireEvent.click(screen.getByTestId("desk-os-bubble-tc_4"));
    expect(screen.getByTestId("desk-os-chat-grid").getAttribute("data-layout-count")).toBe("4");
    expect(screen.queryByTestId("desk-os-messenger-dock")).toBeNull();
  });

  it("auto-minimizes the oldest visible chat into the Messenger dock when opening a 7th panel", () => {
    const onNotify = vi.fn();
    saveTaskChatPanels("dev@example.com", [
      makePanel(1),
      makePanel(2),
      makePanel(3),
      makePanel(4),
      makePanel(5),
      makePanel(6),
    ]);
    render(<VRDeskOSWorkspace {...makeProps({ onNotify })} />);

    fireEvent.click(screen.getByTestId("desk-os-add-task-btn"));
    fireEvent.change(screen.getByTestId("desk-os-new-title"), { target: { value: "Task 7" } });
    fireEvent.click(screen.getByTestId("desk-os-create-submit"));

    expect(screen.getByTestId("desk-os-chat-grid").getAttribute("data-layout-count")).toBe("6");
    expect(screen.getByTestId("desk-os-bubble-tc_1")).toBeTruthy();
    expect(onNotify).toHaveBeenCalledTimes(1);
  });

  it("shows strictly the selected tab (Team or AI Bot) and supports two-way + Gate forwarding", () => {
    saveTaskChatPanels("dev@example.com", [
      makePanel(1, { jiraKey: "PAY-88", botId: "bot-alpha", activeTab: "team" }),
    ]);
    render(<VRDeskOSWorkspace {...makeProps()} />);

    const panel = screen.getByTestId("desk-os-panel-tc_1");
    expect(panel.getAttribute("data-active-tab")).toBe("team");
    expect(within(panel).getByTestId("mock-badev-body")).toBeTruthy();
    expect(within(panel).queryByTestId("mock-session-panel")).toBeNull();

    // Forward Team message -> switches same panel to AI tab with prefill
    fireEvent.click(within(panel).getByTestId("mock-team-forward-ai"));
    expect(panel.getAttribute("data-active-tab")).toBe("ai");
    expect(within(panel).getByTestId("mock-session-panel")).toBeTruthy();
    expect(within(panel).queryByTestId("mock-badev-body")).toBeNull();
    expect(within(panel).getByTestId("mock-ai-prefill").textContent).toContain("VNPay QR v2");

    // Forward AI message -> switches back to Team tab with prefill
    fireEvent.click(within(panel).getByTestId("mock-ai-forward-team"));
    expect(panel.getAttribute("data-active-tab")).toBe("team");
    expect(within(panel).getByTestId("mock-badev-prefill").textContent).toContain("API sẵn sàng");

    // Switch manually to AI tab and forward Gate ("Hỏi BA") -> back to Team tab with blocker question
    fireEvent.click(within(panel).getByTestId("desk-os-panel-tab-ai-tc_1"));
    expect(panel.getAttribute("data-active-tab")).toBe("ai");
    fireEvent.click(within(panel).getByTestId("mock-gate-forward-ba"));
    expect(panel.getAttribute("data-active-tab")).toBe("team");
    expect(within(panel).getByTestId("mock-badev-prefill").textContent).toContain("question:");
    expect(within(panel).getByTestId("mock-badev-prefill").textContent).toContain("Duyệt deploy?");
  });

  it("binds dedicated sessions per task and shows BA-resolved Gate confirmation in AI Bot tab", async () => {
    const onResolveGate = vi.fn(async () => {});
    const resolvedBaMsg: BaDevMessage = {
      id: "qst-ba-1",
      threadId: "th-88",
      senderUid: "u-dev",
      senderName: "Dev",
      senderRole: "dev",
      kind: "question",
      body: "Gate gate-1 đang chờ chốt với BA:\nDuyệt deploy?",
      severity: "blocker",
      optionA: "approve",
      optionB: "reject",
      resolutionStatus: "resolved",
      selectedOption: "A",
      decisionNote: "OK deploy lên staging",
      resolvedByUid: "u-ba",
      resolvedByName: "Minh BA",
    };

    saveTaskChatPanels("dev@example.com", [
      makePanel(1, {
        jiraKey: "PAY-88",
        botId: "bot-alpha",
        sessionId: "sess-01",
        threadId: "th-88",
        linkedGateId: "gate-1",
        linkedGateQuestionId: "qst-ba-1",
        activeTab: "ai",
      }),
      makePanel(2, {
        jiraKey: "PAY-89",
        botId: "bot-alpha",
        activeTab: "ai",
      }),
    ]);

    render(
      <VRDeskOSWorkspace
        {...makeProps({
          onResolveGate,
          teamMessagesOverride: { "th-88": [resolvedBaMsg] },
        })}
      />,
    );

    const panel1 = screen.getByTestId("desk-os-panel-tc_1");
    const panel2 = screen.getByTestId("desk-os-panel-tc_2");
    expect(within(panel1).getByTestId("mock-session-id").textContent).toBe("sess-01");
    expect(within(panel2).getByTestId("mock-session-id").textContent).toBe("sess-02");

    // Gate suggestion card appears in AI tab and resolves on confirmation click
    expect(screen.getByTestId("desk-os-gate-suggestion-tc_1-gate-1")).toBeTruthy();
    fireEvent.click(screen.getByTestId("desk-os-gate-suggestion-confirm-tc_1-gate-1"));
    expect(onResolveGate).toHaveBeenCalledWith(sampleGate, "approve", "[BA Minh BA]: OK deploy lên staging");

    // Creating a dedicated session binds new session ID to panel 2
    fireEvent.click(screen.getByTestId("desk-os-panel-new-session-tc_2"));
    await vi.waitFor(() => {
      expect(within(panel2).getByTestId("mock-session-id").textContent).toBe("sess-new-77");
    });
    expect(launchBotMock).toHaveBeenCalledTimes(1);
  });
});
