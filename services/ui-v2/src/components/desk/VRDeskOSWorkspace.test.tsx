import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { GitCommitFeed } from "@/lib/session";
import { VRDeskOSWorkspace, type VRDeskOSWorkspaceProps } from "./VRDeskOSWorkspace";
import type { BaDevMessage } from "./vrBaDevSync";
import { saveTaskChatPanels, type TaskChatPanelItem } from "./vrTaskChatGrid";

const launchBotMock = vi.hoisted(() => vi.fn(async () => ({ id: "sess-new-77", orcaSessionId: "sess-new-77" })));
const fetchOrcaReposMock = vi.hoisted(() =>
  vi.fn(async () => [
    { orcaRepoId: "r-1", name: "agentos", path: "/repos/agentos", url: "" },
    { orcaRepoId: "r-2", name: "payments", path: "/repos/payments", url: "" },
  ]),
);

const fetchGateDiffSummaryMock = vi.hoisted(() =>
  vi.fn(async () => ({
    available: true,
    gateId: "gate-1",
    repoPath: "/repos/agentos",
    repoName: "agentos",
    branch: "feat/pay-88",
    totalFiles: 2,
    insertions: 18,
    deletions: 4,
    files: [
      { path: "src/payments/webhook.ts", status: "M", insertions: 14, deletions: 4 },
      { path: "src/payments/webhook.test.ts", status: "A", insertions: 4, deletions: 0 },
    ],
    patchExcerpt: "diff --git a/src/payments/webhook.ts b/src/payments/webhook.ts\n@@ -10,2 +10,3 @@\n-oldRetry()\n+newRetry()",
    truncated: false,
  })),
);

const fetchGitCommitFeedMock = vi.hoisted(() =>
  vi.fn<() => Promise<GitCommitFeed>>(async () => ({
    available: true,
    repoPath: "/repos/agentos",
    repoName: "agentos",
    branch: "main",
    dirtyCount: 0,
    repos: [{ name: "agentos", path: "/repos/agentos" }],
    commits: [],
  })),
);

const fetchGitCommitDiffMock = vi.hoisted(() =>
  vi.fn(async (hash: string) => ({
    available: true,
    hash,
    patchExcerpt: "",
    truncated: false,
  })),
);

vi.mock("@/lib/session", () => ({
  launchBot: launchBotMock,
  fetchOrcaRepos: fetchOrcaReposMock,
  fetchGateDiffSummary: fetchGateDiffSummaryMock,
  fetchGitCommitFeed: fetchGitCommitFeedMock,
  fetchGitCommitDiff: fetchGitCommitDiffMock,
}));

vi.mock("./VRBaDevChatWidgetBody", () => ({
  VRBaDevChatWidgetBody: ({
    defaultTitle,
    defaultJiraKey,
    externalPrefill,
    onForwardToAi,
    onMessagesLoaded,
    onQuestionSubmitted,
  }: {
    defaultTitle?: string;
    defaultJiraKey?: string;
    externalPrefill?: { body: string; kind: string; optionA?: string } | null;
    onForwardToAi?: (prompt: string) => void;
    onMessagesLoaded?: (threadId: string, messages: BaDevMessage[]) => void;
    onQuestionSubmitted?: (thread: { id: string; title: string; jiraKey: string }, msgId: string, body: string) => void;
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
      {onQuestionSubmitted && (
        <button
          type="button"
          data-testid="mock-team-submit-gate-question"
          onClick={() =>
            onQuestionSubmitted(
              { id: "th-live-1", title: "Live Gate Thread", jiraKey: "PAY-88" },
              "q-live-1",
              "Gate gate-1 đang chờ chốt với BA:\nDuyệt deploy?",
            )
          }
        >
          Submit Q
        </button>
      )}
      {onMessagesLoaded && (
        <button
          type="button"
          data-testid="mock-team-emit-resolved-gate"
          onClick={() =>
            onMessagesLoaded("th-live-1", [
              {
                id: "q-live-1",
                threadId: "th-live-1",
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
                decisionNote: "BA đồng ý deploy",
                resolvedByUid: "u-ba",
                resolvedByName: "Lan BA",
              },
            ])
          }
        >
          Emit Resolved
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
    onTasksUpdated,
  }: {
    bot: BotBubble;
    activeSessionIdOverride?: string | null;
    prefillText?: string;
    gates?: PendingGate[];
    onForwardToTeam?: (payload: { kind: "chat" | "question"; body: string }) => void;
    onForwardGateToBa?: (gate: PendingGate) => void;
    onTasksUpdated?: (tasks: BotTask[]) => void;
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
      {onTasksUpdated && (
        <button
          type="button"
          data-testid="mock-ai-assign-task"
          onClick={() =>
            onTasksUpdated([
              {
                taskId: "task-live-99",
                title: "Implement VNPay refund",
                spec: "Add refund webhook handler",
                status: "running",
                deps: [],
                result: null,
                runId: "run-99",
                botId: bot.id,
              },
            ])
          }
        >
          Giao task live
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
    expect(screen.getByTestId("desk-os-widget-hw_git_commits")).toBeTruthy();
    expect(screen.getByTestId("desk-os-widget-hw_sessions")).toBeTruthy();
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
    expect(screen.queryByTestId("desk-os-new-title")).toBeNull();
    fireEvent.click(screen.getByTestId("desk-os-create-submit"));

    expect(screen.getByTestId("desk-os-chat-grid").getAttribute("data-layout-count")).toBe("6");
    expect(screen.getByTestId("desk-os-bubble-tc_1")).toBeTruthy();
    expect(onNotify).toHaveBeenCalledTimes(1);
  });

  it("only allows creating AI chat from + Task Chat and requires a task inside bot frame before opening BA chat", () => {
    const onNotify = vi.fn();
    render(<VRDeskOSWorkspace {...makeProps({ initialScreen: "work", companyTasks: [], onNotify })} />);

    // Empty work state should not allow creating a taskless BA-DEV chat
    expect(screen.getByTestId("desk-os-empty")).toBeTruthy();
    expect(screen.queryByTestId("desk-os-empty-open-chat")).toBeNull();
    expect(screen.getByTestId("desk-os-empty-open-ai")).toBeTruthy();

    // + Task Chat popover only offers AI bot selection (no BA-DEV live tab or blank title inputs)
    fireEvent.click(screen.getByTestId("desk-os-add-task-btn"));
    const menu = screen.getByTestId("desk-os-add-menu");
    expect(within(menu).getByTestId("desk-os-new-bot-select")).toBeTruthy();
    expect(within(menu).queryByTestId("desk-os-new-title")).toBeNull();
    expect(within(menu).queryByTestId("desk-os-new-jira")).toBeNull();
    fireEvent.click(within(menu).getByTestId("desk-os-create-submit"));

    const panel = screen.getByTestId("desk-os-panel-ai_bot-alpha");
    expect(panel.getAttribute("data-active-tab")).toBe("ai");
    expect(within(panel).getByTestId("mock-session-panel")).toBeTruthy();

    // Before a task exists, opening BA chat from inside the AI frame or Team tab is blocked
    const openBaBtn = within(panel).getByTestId("desk-os-panel-open-ba-ai_bot-alpha");
    expect(openBaBtn.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(openBaBtn);
    expect(panel.getAttribute("data-active-tab")).toBe("ai");
    expect(within(panel).queryByTestId("mock-badev-body")).toBeNull();
    expect(onNotify).toHaveBeenCalledTimes(1);

    fireEvent.click(within(panel).getByTestId("desk-os-panel-tab-team-ai_bot-alpha"));
    expect(panel.getAttribute("data-active-tab")).toBe("ai");
    expect(onNotify).toHaveBeenCalledTimes(2);

    // Once a task exists on the bot, opening BA chat inside the bot frame unlocks and opens Team tab with task context
    fireEvent.click(within(panel).getByTestId("mock-ai-assign-task"));
    expect(openBaBtn.getAttribute("aria-disabled")).toBe("false");
    fireEvent.click(openBaBtn);
    expect(panel.getAttribute("data-active-tab")).toBe("team");
    const baBody = within(panel).getByTestId("mock-badev-body");
    expect(baBody.textContent).toContain("Implement VNPay refund");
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

    // Gate suggestion card appears in AI tab and opens GateApproveModal with detailed diff open before resolving
    expect(screen.getByTestId("desk-os-gate-suggestion-tc_1-gate-1")).toBeTruthy();
    fireEvent.click(screen.getByTestId("desk-os-gate-suggestion-confirm-tc_1-gate-1"));
    expect(screen.getByTestId("gate-approve-modal")).toBeTruthy();
    expect(await screen.findByTestId("gate-approve-diff-stats")).toBeTruthy();
    expect(screen.getByTestId("gate-approve-diff-files").textContent).toContain("src/payments/webhook.ts");
    expect(screen.getByTestId("gate-approve-diff-patch").textContent).toContain("newRetry()");
    expect(onResolveGate).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("gate-approve-confirm"));
    await vi.waitFor(() => {
      expect(onResolveGate).toHaveBeenCalledWith(sampleGate, "approve", "[BA Minh BA]: OK deploy lên staging");
      expect(screen.queryByTestId("gate-approve-modal")).toBeNull();
      expect(screen.queryByTestId("desk-os-gate-suggestion-tc_1-gate-1")).toBeNull();
    });

    // Creating a dedicated session opens the modal, lets user pick repo/prompt, and binds the new session ID
    fireEvent.click(screen.getByTestId("desk-os-panel-new-session-tc_2"));
    expect(screen.getByTestId("desk-os-session-launch-modal")).toBeTruthy();
    await screen.findByRole("option", { name: "payments" });
    fireEvent.change(screen.getByTestId("desk-os-session-repo-select"), {
      target: { value: "/repos/payments" },
    });
    fireEvent.change(screen.getByTestId("desk-os-session-prompt-input"), {
      target: { value: "[PAY-89] Bám sát Decision Log" },
    });
    fireEvent.click(screen.getByTestId("desk-os-session-launch-submit"));
    await vi.waitFor(() => {
      expect(within(panel2).getByTestId("mock-session-id").textContent).toBe("sess-new-77");
    });
    expect(launchBotMock).toHaveBeenCalledWith({
      agent: "bot-alpha",
      worktree: "path:/repos/payments",
      prompt: "[PAY-89] Bám sát Decision Log",
    });
  });

  it("supports Split View on wide panels and closes live Gate -> BA -> AI loop via callbacks", async () => {
    const onResolveGate = vi.fn(async () => {});
    saveTaskChatPanels("dev@example.com", [
      makePanel(1, { jiraKey: "PAY-88", botId: "bot-alpha", activeTab: "ai" }),
    ]);

    render(<VRDeskOSWorkspace {...makeProps({ onResolveGate })} />);

    const panel = screen.getByTestId("desk-os-panel-tc_1");
    expect(panel.getAttribute("data-col-span")).toBe("6");
    expect(panel.getAttribute("data-split-view")).toBe("false");

    // Enable Split View -> both Team and AI mounted side-by-side
    fireEvent.click(screen.getByTestId("desk-os-panel-split-tc_1"));
    expect(panel.getAttribute("data-split-view")).toBe("true");
    expect(within(panel).getByTestId("mock-badev-body")).toBeTruthy();
    expect(within(panel).getByTestId("mock-session-panel")).toBeTruthy();

    // Forward Gate to BA while keeping Split View open
    fireEvent.click(within(panel).getByTestId("mock-gate-forward-ba"));
    expect(panel.getAttribute("data-split-view")).toBe("true");
    expect(within(panel).getByTestId("mock-badev-prefill").textContent).toContain("Duyệt deploy?");
    expect(within(panel).getByTestId("desk-os-panel-status-tc_1").textContent).toBe("Chờ BA");

    // Submit question & receive live Firestore message update -> suggestion banner appears in AI pane
    fireEvent.click(within(panel).getByTestId("mock-team-submit-gate-question"));
    fireEvent.click(within(panel).getByTestId("mock-team-emit-resolved-gate"));

    expect(screen.getByTestId("desk-os-gate-suggestion-tc_1-gate-1")).toBeTruthy();
    expect(within(panel).getByTestId("desk-os-panel-status-tc_1").textContent).toBe("Cần duyệt");

    // Confirm suggestion opens diff modal, then confirms and clears banner + linked gate state
    fireEvent.click(screen.getByTestId("desk-os-gate-suggestion-confirm-tc_1-gate-1"));
    expect(screen.getByTestId("gate-approve-modal")).toBeTruthy();
    await screen.findByTestId("gate-approve-diff-stats");
    fireEvent.click(screen.getByTestId("gate-approve-confirm"));
    await vi.waitFor(() => {
      expect(onResolveGate).toHaveBeenCalledWith(sampleGate, "approve", "[BA Lan BA]: BA đồng ý deploy");
      expect(screen.queryByTestId("gate-approve-modal")).toBeNull();
      expect(screen.queryByTestId("desk-os-gate-suggestion-tc_1-gate-1")).toBeNull();
    });
  });

  it("adds, toggles, and deletes interactive subtasks inside Task Chat with real-time progress bar sync", () => {
    saveTaskChatPanels("dev@example.com", [
      makePanel(1, { jiraKey: "PAY-55", activeTab: "team" }),
    ]);

    render(<VRDeskOSWorkspace {...makeProps({ companyTasks: [] })} />);

    const panel = screen.getByTestId("desk-os-panel-tc_1");
    expect(within(panel).queryByTestId("desk-os-panel-progress-tc_1")).toBeNull();

    // Open interactive subtasks drawer in Task Chat panel
    fireEvent.click(within(panel).getByTestId("desk-os-panel-subtasks-toggle-tc_1"));
    const input = within(panel).getByTestId("desk-os-panel-subtask-input-tc_1");

    fireEvent.change(input, { target: { value: "Viết unit test" } });
    fireEvent.click(within(panel).getByTestId("desk-os-panel-subtask-add-tc_1"));
    fireEvent.change(input, { target: { value: "Kiểm tra staging" } });
    fireEvent.click(within(panel).getByTestId("desk-os-panel-subtask-add-tc_1"));

    const progress = within(panel).getByTestId("desk-os-panel-progress-tc_1");
    expect(progress.getAttribute("data-completed")).toBe("0");
    expect(progress.getAttribute("data-total")).toBe("2");
    expect(progress.getAttribute("data-percent")).toBe("0");

    // Toggle first checkbox -> 50% immediately
    const checkboxes = within(panel)
      .getByTestId("desk-os-panel-subtasks-tc_1")
      .querySelectorAll<HTMLInputElement>('input[type="checkbox"]');
    expect(checkboxes.length).toBe(2);
    fireEvent.click(checkboxes[0]);

    expect(progress.getAttribute("data-completed")).toBe("1");
    expect(progress.getAttribute("data-percent")).toBe("50");

    // Toggle second checkbox -> 100%
    fireEvent.click(checkboxes[1]);
    expect(progress.getAttribute("data-completed")).toBe("2");
    expect(progress.getAttribute("data-percent")).toBe("100");

    // Delete first subtask -> 1/1 = 100%
    const deleteBtns = within(panel)
      .getByTestId("desk-os-panel-subtasks-tc_1")
      .querySelectorAll<HTMLButtonElement>('[data-testid^="desk-os-panel-subtask-del-"]');
    fireEvent.click(deleteBtns[0]);
    expect(progress.getAttribute("data-completed")).toBe("1");
    expect(progress.getAttribute("data-total")).toBe("1");
  });

  it("opens linked Jira Task Chat panel directly when clicking auto-matched Jira key in Home Git Commit Feed", async () => {
    fetchGitCommitFeedMock.mockResolvedValue({
      available: true,
      repoPath: "/repos/agentos",
      repoName: "agentos",
      branch: "feat/pay-777",
      dirtyCount: 1,
      repos: [{ name: "agentos", path: "/repos/agentos" }],
      commits: [
        {
          hash: "deadbeef1234567890abcdef1234567890abcdef",
          shortHash: "deadbee",
          author: "An Nguyen",
          authorInitials: "AN",
          timestamp: "2026-12-31T02:00:00Z",
          relativeTime: "2m ago",
          refs: ["HEAD -> feat/pay-777"],
          subject: "feat(PAY-777): wire webhook signature check",
          filesChanged: 1,
          insertions: 12,
          deletions: 1,
        },
      ],
    });

    const onNotify = vi.fn();
    render(<VRDeskOSWorkspace {...makeProps({ initialScreen: "home", onNotify })} />);

    const jiraChip = await screen.findByTestId("git-commit-jira-deadbee-PAY-777");
    fireEvent.click(jiraChip);

    expect(screen.getByTestId("desk-os-chat-grid")).toBeTruthy();
    const openedPanel = screen.getByTestId("desk-os-panel-jira_PAY-777");
    expect(openedPanel.textContent).toContain("PAY-777");
    expect(openedPanel.textContent).toContain("feat(PAY-777): wire webhook signature check");
    expect(onNotify).toHaveBeenCalled();
  });

  it("supports dragging panel headers to reorder and Alt+2/Z/M/P keyboard shortcuts", () => {
    saveTaskChatPanels("dev@example.com", [makePanel(1), makePanel(2), makePanel(3)]);
    render(<VRDeskOSWorkspace {...makeProps()} />);

    const grid = screen.getByTestId("desk-os-chat-grid");
    const header1 = screen.getByTestId("desk-os-panel-header-tc_1");
    const panel3 = screen.getByTestId("desk-os-panel-tc_3");

    const dataTransfer = {
      effectAllowed: "move",
      dropEffect: "move",
      setData: vi.fn(),
      getData: vi.fn(() => "tc_1"),
    };
    fireEvent.dragStart(header1, { dataTransfer });
    fireEvent.dragOver(panel3, { dataTransfer });
    fireEvent.drop(panel3, { dataTransfer });
    fireEvent.dragEnd(header1, { dataTransfer });

    const orderedIds = Array.from(grid.querySelectorAll("[data-testid^='desk-os-panel-tc_']")).map((el) =>
      el.getAttribute("data-testid"),
    );
    expect(orderedIds).toEqual([
      "desk-os-panel-tc_2",
      "desk-os-panel-tc_3",
      "desk-os-panel-tc_1",
    ]);

    // Alt+P toggles presets popover
    fireEvent.keyDown(window, { key: "p", code: "KeyP", altKey: true });
    expect(screen.getByTestId("desk-os-presets-menu")).toBeTruthy();
    fireEvent.keyDown(window, { key: "p", code: "KeyP", altKey: true });
    expect(screen.queryByTestId("desk-os-presets-menu")).toBeNull();

    // Alt+2 selects panel 2 (tc_3 after reorder), Alt+Z maximizes it, Alt+M minimizes it
    fireEvent.keyDown(window, { key: "2", code: "Digit2", altKey: true });
    expect(screen.getByTestId("desk-os-panel-tc_3").getAttribute("data-mobile-active")).toBe("true");
    fireEvent.keyDown(window, { key: "z", code: "KeyZ", altKey: true });
    expect(screen.getByTestId("desk-os-panel-tc_3").getAttribute("data-col-span")).toBe("6");
    fireEvent.keyDown(window, { key: "m", code: "KeyM", altKey: true });
    expect(screen.getByTestId("desk-os-bubble-tc_3")).toBeTruthy();
  });

  it("renders cloud sync status button and triggers onTriggerCloudSync callback", () => {
    const onTriggerCloudSync = vi.fn();
    render(
      <VRDeskOSWorkspace
        {...makeProps()}
        cloudSyncStatus="synced"
        lastCloudSyncAt="14:30"
        onTriggerCloudSync={onTriggerCloudSync}
      />,
    );
    const btn = screen.getByTestId("desk-cloud-sync-btn");
    expect(btn.textContent).toContain("Cloud 14:30");
    fireEvent.click(btn);
    expect(onTriggerCloudSync).toHaveBeenCalledTimes(1);
  });

  it("shows Cloud sync error reason and retry label when cloudSyncStatus is error", () => {
    const onTriggerCloudSync = vi.fn();
    render(
      <VRDeskOSWorkspace
        {...makeProps()}
        cloudSyncStatus="error"
        cloudSyncError="Permission denied"
        onTriggerCloudSync={onTriggerCloudSync}
      />,
    );
    const btn = screen.getByTestId("desk-cloud-sync-btn");
    expect(btn.textContent).toContain("Lỗi");
    expect(btn.getAttribute("title")).toContain("Permission denied");
    fireEvent.click(btn);
    expect(onTriggerCloudSync).toHaveBeenCalledTimes(1);
  });

  it("supports renaming, overwriting, and marking a default startup preset plus smart bot hint", () => {
    const onNotify = vi.fn();
    saveTaskChatPanels("dev@example.com", [makePanel(1, { title: "UI Header" })]);
    render(<VRDeskOSWorkspace {...makeProps({ onNotify })} />);

    // Open presets menu, save a preset
    fireEvent.click(screen.getByTestId("desk-os-presets-btn"));
    fireEvent.change(screen.getByTestId("desk-os-preset-name-input"), { target: { value: "Morning Shift" } });
    fireEvent.click(screen.getByTestId("desk-os-preset-save-btn"));

    const row = screen.getByTestId(/^desk-os-preset-row-/);
    const presetId = row.getAttribute("data-testid")!.replace("desk-os-preset-row-", "");

    // Set as startup default -> badge & startup banner appear
    fireEvent.click(screen.getByTestId(`desk-os-preset-default-${presetId}`));
    expect(screen.getByTestId(`desk-os-preset-default-badge-${presetId}`)).toBeTruthy();
    expect(screen.getByTestId("desk-os-presets-startup-banner").textContent).toContain("Morning Shift");

    // Rename inline, Escape cancels rename without closing popover
    fireEvent.click(screen.getByTestId(`desk-os-preset-rename-${presetId}`));
    expect(screen.getByTestId(`desk-os-preset-rename-input-${presetId}`)).toBeTruthy();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId(`desk-os-preset-rename-input-${presetId}`)).toBeNull();
    expect(screen.getByTestId("desk-os-presets-menu")).toBeTruthy();

    // Rename inline and save
    fireEvent.click(screen.getByTestId(`desk-os-preset-rename-${presetId}`));
    fireEvent.change(screen.getByTestId(`desk-os-preset-rename-input-${presetId}`), {
      target: { value: "Afternoon Shift" },
    });
    fireEvent.click(screen.getByTestId(`desk-os-preset-rename-save-${presetId}`));
    expect(screen.getByTestId(`desk-os-preset-apply-${presetId}`).textContent).toContain("Afternoon Shift");

    // Overwrite preset with 2-step inline confirmation
    fireEvent.click(screen.getByTestId(`desk-os-preset-update-${presetId}`));
    expect(screen.getByTestId(`desk-os-preset-overwrite-panel-${presetId}`)).toBeTruthy();
    fireEvent.click(screen.getByTestId(`desk-os-preset-update-confirm-${presetId}`));
    expect(screen.queryByTestId(`desk-os-preset-overwrite-panel-${presetId}`)).toBeNull();
    expect(onNotify).toHaveBeenCalledWith(expect.stringContaining("Afternoon Shift"));

    // Open Add Task Chat popover and type a React UI task -> smart bot suggestion chip appears
    fireEvent.click(screen.getByTestId("desk-os-add-task-btn"));
    fireEvent.change(screen.getByTestId("desk-os-new-title"), { target: { value: "Fix React modal layout" } });
    const suggestion = screen.getByTestId("desk-os-smart-bot-suggestion");
    expect(suggestion.textContent).toContain("Alpha Dev");
  });

  it("auto-loads default preset after delayed Cloud preset hydration when no panels are open", () => {
    const onNotify = vi.fn();
    const { rerender } = render(
      <VRDeskOSWorkspace
        {...makeProps({ onNotify })}
        panels={[]}
        taskChatPresets={[]}
        onChangePanels={vi.fn()}
      />,
    );

    // Initially no default preset yet -> stays on home
    expect(screen.getByTestId("desk-os-home-screen")).toBeTruthy();

    // Simulate Firestore hydrating a default preset later
    const onChangePanels = vi.fn();
    rerender(
      <VRDeskOSWorkspace
        {...makeProps({ onNotify })}
        panels={[]}
        taskChatPresets={[
          {
            id: "pr_default",
            name: "Daily Ops",
            panels: [makePanel(7, { title: "PAY-70" })],
            updatedAt: "2026-12-31T00:00:00.000Z",
            isDefault: true,
          },
        ]}
        onChangePanels={onChangePanels}
      />,
    );

    expect(onChangePanels).toHaveBeenCalledTimes(1);
    expect(onNotify).toHaveBeenCalledWith(expect.stringContaining("Daily Ops"));
  });
});
