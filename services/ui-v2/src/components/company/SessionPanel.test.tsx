import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { BotBubble, BotTask } from "@/lib/companyTypes";
import { SessionPanel } from "./SessionPanel";

const sampleBot: BotBubble = {
  id: "bot-alpha",
  name: "Alpha Dev",
  kind: "chat",
  repo: "agentos",
  status: "working",
  sessions: [{ sessionId: "sess-01", status: "working", repo: "agentos" }],
};

const sampleTasks: BotTask[] = [
  {
    taskId: "t-1",
    title: "Implement webhook guard",
    spec: "Verify HMAC signature\n- [ ] Add unit test\n- [ ] Validate timestamp",
    status: "dispatched",
    deps: [],
    result: null,
    runId: "run-1",
    botId: "bot-alpha",
  },
];

const getChatMock = vi.hoisted(() =>
  vi.fn(async () => ({
    sessionId: "sess-01",
    state: "working",
    messages: [
      {
        who: "worker" as const,
        text: "Checklist thực thi:\n- [ ] Check payload schema\n- [ ] Run vitest",
        ts: "2026-12-31T01:00:00Z",
      },
    ],
  })),
);

vi.mock("@/lib/session", () => ({
  cancelTask: vi.fn(),
  dispatchTask: vi.fn(),
  fetchBotTasks: vi.fn(async () => sampleTasks),
  fetchChatHistory: vi.fn(async () => []),
  fetchTicketBoard: vi.fn(async () => []),
  forceDispatchTask: vi.fn(),
  getChat: getChatMock,
  retryTask: vi.fn(),
  sendChat: vi.fn(),
  sendChatStream: vi.fn(),
  triggerPeerReview: vi.fn(),
  updateTask: vi.fn(async () => ({ task: sampleTasks[0] })),
}));

describe("SessionPanel", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("does not trigger maximum update depth when parent passes inline onTasksUpdated callback", async () => {
    const onEmitCount = vi.fn();

    function Host() {
      const [tasksByBot, setTasksByBot] = useState<Record<string, BotTask[]>>({});
      return (
        <div>
          <span data-testid="task-count">{tasksByBot["bot-alpha"]?.length ?? 0}</span>
          <SessionPanel
            bot={sampleBot}
            panelMode
            onClose={() => undefined}
            gates={[]}
            sentGateIds={new Set()}
            gateDeliveries={{}}
            onResolveGate={async () => undefined}
            onOpenTicket={() => undefined}
            onTasksUpdated={(list) => {
              onEmitCount();
              setTasksByBot((prev) => ({ ...prev, "bot-alpha": list }));
            }}
          />
        </div>
      );
    }

    const { getByTestId } = render(<Host />);

    await waitFor(() => {
      expect(getByTestId("task-count").textContent).toBe("1");
    });
    expect(onEmitCount).toHaveBeenCalledTimes(1);
  });

  it("updates TaskCard and Chat active-task progress bar in real time when subtasks are toggled, added, or removed", async () => {
    const onTasksUpdated = vi.fn();
    render(
      <SessionPanel
        bot={sampleBot}
        panelMode
        onClose={() => undefined}
        gates={[]}
        sentGateIds={new Set()}
        gateDeliveries={{}}
        onResolveGate={async () => undefined}
        onOpenTicket={() => undefined}
        onTasksUpdated={onTasksUpdated}
      />,
    );

    // Chat tab shows active task strip progress + interactive active subtasks drawer + interactive message checklist
    await waitFor(() => {
      expect(screen.getByTestId("chat-active-task-progress").getAttribute("data-percent")).toBe("0");
    });
    const chatMsgCheck = await screen.findByTestId("chat-msg-0-check-0");
    expect((chatMsgCheck as HTMLInputElement).checked).toBe(false);
    fireEvent.click(chatMsgCheck);
    expect((chatMsgCheck as HTMLInputElement).checked).toBe(true);

    fireEvent.click(screen.getByTestId("chat-active-subtasks-toggle"));
    fireEvent.click(screen.getByTestId("chat-active-subtask-check-0"));
    expect(screen.getByTestId("chat-active-task-progress").getAttribute("data-percent")).toBe("50");
    expect(screen.getByTestId("chat-active-subtasks-drawer-progress").getAttribute("data-completed")).toBe("1");

    // Switch to Tasks tab -> TaskCard reflects live 50% state and lets user toggle/add/remove subtasks
    fireEvent.click(screen.getByTestId("panel-tab-tasks"));
    const cardProgress = screen.getByTestId("task-progress-t-1");
    expect(cardProgress.getAttribute("data-percent")).toBe("50");
    expect(screen.getByTestId("task-card-t-1").textContent).toContain("Verify HMAC signature");

    // Toggle second item -> 100%
    fireEvent.click(screen.getByTestId("task-subtask-check-t-1-1"));
    expect(cardProgress.getAttribute("data-completed")).toBe("2");
    expect(cardProgress.getAttribute("data-percent")).toBe("100");

    // Add third subtask -> 2/3 (67%)
    fireEvent.click(screen.getByTestId("task-subtask-add-btn-t-1"));
    fireEvent.change(screen.getByTestId("task-subtask-input-t-1"), {
      target: { value: "Deploy canary" },
    });
    fireEvent.click(screen.getByTestId("task-subtask-save-t-1"));
    expect(cardProgress.getAttribute("data-total")).toBe("3");
    expect(cardProgress.getAttribute("data-percent")).toBe("67");

    // Remove the un-checked third item -> back to 2/2 (100%)
    fireEvent.click(screen.getByTestId("task-subtask-del-t-1-2"));
    expect(cardProgress.getAttribute("data-total")).toBe("2");
    expect(cardProgress.getAttribute("data-percent")).toBe("100");

    // Parent onTasksUpdated received latest spec string
    const lastEmitted = onTasksUpdated.mock.calls.at(-1)?.[0] as BotTask[];
    expect(lastEmitted[0]?.spec).toContain("- [x] Add unit test");
    expect(lastEmitted[0]?.spec).toContain("- [x] Validate timestamp");
  });

  it("supports Shift+Enter newline without sending, attaches prefillText as non-destructive quote chip, and streams replies", async () => {
    const { sendChatStream } = await import("@/lib/session");
    const sendChatStreamMock = vi.mocked(sendChatStream);
    sendChatStreamMock.mockClear();
    sendChatStreamMock.mockImplementation(async (_sid, _text, onDelta) => {
      onDelta("Streaming ");
      onDelta("chunk!");
      return { ok: true, mode: "orca", reply: "Streaming chunk!" };
    });

    function Host() {
      const [prefill, setPrefill] = useState<{ text: string; version: number } | null>(null);
      return (
        <div>
          <button
            type="button"
            data-testid="trigger-prefill"
            onClick={() => setPrefill({ text: "BA chốt chọn Option A", version: 1 })}
          >
            Prefill
          </button>
          <SessionPanel
            bot={sampleBot}
            panelMode
            prefillText={prefill?.text}
            prefillVersion={prefill?.version ?? 0}
            onClose={() => undefined}
            gates={[]}
            sentGateIds={new Set()}
            gateDeliveries={{}}
            onResolveGate={async () => undefined}
            onOpenTicket={() => undefined}
          />
        </div>
      );
    }

    render(<Host />);

    const input = (await screen.findByTestId("chat-input")) as HTMLTextAreaElement;
    expect(input.tagName).toBe("TEXTAREA");

    fireEvent.change(input, { target: { value: "Dòng ghi chú đang gõ" } });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: true });
    expect(sendChatStreamMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("trigger-prefill"));
    expect(screen.getByTestId("ai-quoted-context").textContent).toContain("BA chốt chọn Option A");
    expect(input.value).toBe("Dòng ghi chú đang gõ");

    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
    await waitFor(() => {
      expect(sendChatStreamMock).toHaveBeenCalledTimes(1);
    });
    expect(sendChatStreamMock).toHaveBeenCalledWith(
      "sess-01",
      "BA chốt chọn Option A\n\nDòng ghi chú đang gõ",
      expect.any(Function),
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(await screen.findByText("Streaming chunk!")).toBeTruthy();
    expect(screen.queryByTestId("ai-quoted-context")).toBeNull();
  });

  it("restores draft and shows retry banner when sending fails", async () => {
    const { sendChatStream } = await import("@/lib/session");
    const sendChatStreamMock = vi.mocked(sendChatStream);
    sendChatStreamMock.mockReset();
    sendChatStreamMock.mockRejectedValueOnce(new Error("Orca unreachable"));
    sendChatStreamMock.mockImplementationOnce(async (_sid, _text, onDelta) => {
      onDelta("Recovered reply");
      return { ok: true, mode: "orca", reply: "Recovered reply" };
    });

    const bot: BotBubble = {
      id: "bot-retry",
      name: "coder",
      kind: "chat",
      repo: "agentos",
      status: "idle",
      bound: true,
      sessions: [{ sessionId: "sess-retry", repo: "agentos", status: "idle", kind: "chat" }],
    };

    render(
      <SessionPanel
        bot={bot}
        panelMode
        onClose={() => undefined}
        gates={[]}
        sentGateIds={new Set()}
        gateDeliveries={{}}
        onResolveGate={async () => undefined}
        onOpenTicket={() => undefined}
      />,
    );
    const input = (await screen.findByTestId("chat-input")) as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: "Kiểm tra build" } });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });

    expect(await screen.findByTestId("chat-retry-banner")).toBeTruthy();
    expect(input.value).toBe("Kiểm tra build");

    fireEvent.click(screen.getByTestId("chat-retry-send-btn"));
    expect(await screen.findByText("Recovered reply")).toBeTruthy();
    expect(screen.queryByTestId("chat-retry-banner")).toBeNull();
  });

  it("aborts active stream cleanly with Stop button and switches to task mode on bare /task", async () => {
    const { sendChatStream } = await import("@/lib/session");
    const sendChatStreamMock = vi.mocked(sendChatStream);
    sendChatStreamMock.mockReset();
    let capturedSignal: AbortSignal | undefined;
    sendChatStreamMock.mockImplementationOnce(async (_sid, _text, _onDelta, opts) => {
      capturedSignal = opts?.signal;
      return new Promise((_resolve, reject) => {
        opts?.signal?.addEventListener("abort", () => {
          reject(new DOMException("Aborted", "AbortError"));
        });
      });
    });

    const bot: BotBubble = {
      id: "bot-stop",
      name: "coder",
      kind: "chat",
      repo: "agentos",
      status: "idle",
      bound: true,
      sessions: [{ sessionId: "sess-stop", repo: "agentos", status: "idle", kind: "chat" }],
    };

    render(
      <SessionPanel
        bot={bot}
        panelMode
        onClose={() => undefined}
        gates={[]}
        sentGateIds={new Set()}
        gateDeliveries={{}}
        onResolveGate={async () => undefined}
        onOpenTicket={() => undefined}
      />,
    );
    const input = (await screen.findByTestId("chat-input")) as HTMLTextAreaElement;

    // Bare /task + Enter should switch into task composer mode instead of chatting
    fireEvent.change(input, { target: { value: "/task" } });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
    expect(screen.getByTestId("chat-send-btn").textContent).toContain("Giao task");
    expect(sendChatStreamMock).not.toHaveBeenCalled();

    // Switch back to chat mode, start streaming, and abort with Stop button
    fireEvent.click(screen.getByText("Chat phiên"));
    fireEvent.change(input, { target: { value: "Chạy phân tích dài" } });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });

    const stopBtn = await screen.findByTestId("chat-stop-stream-btn");
    fireEvent.click(stopBtn);
    await waitFor(() => {
      expect(capturedSignal?.aborted).toBe(true);
    });
    expect(await screen.findByText(/Đã dừng stream phản hồi/)).toBeTruthy();
    expect(screen.queryByTestId("chat-retry-banner")).toBeNull();
  });

  it("supports slash command autocomplete, parameter hints, @mention picker, quick chips, and message quoting", async () => {
    const bot: BotBubble = {
      id: "bot-smart",
      name: "Smart Worker",
      kind: "chat",
      repo: "agentos",
      status: "working",
      bound: true,
      sessions: [{ sessionId: "sess-01", repo: "agentos", status: "working", kind: "chat" }],
    };

    render(
      <SessionPanel
        bot={bot}
        panelMode
        onClose={() => undefined}
        gates={[]}
        sentGateIds={new Set()}
        gateDeliveries={{}}
        onResolveGate={async () => undefined}
        onOpenTicket={() => undefined}
      />,
    );

    const input = (await screen.findByTestId("chat-input")) as HTMLTextAreaElement;

    // 1. Slash command popup & parameter hints
    fireEvent.change(input, { target: { value: "/rev" } });
    expect(screen.getByTestId("composer-slash-popover")).toBeTruthy();
    expect(screen.getByTestId("slash-cmd-review")).toBeTruthy();

    // Tab applies template and shows parameter hint banner
    fireEvent.keyDown(input, { key: "Tab" });
    expect(input.value).toBe("/review shape orca.reviewer");
    expect(screen.queryByTestId("composer-slash-popover")).toBeNull();
    expect(screen.getByTestId("composer-param-hint").textContent).toContain("/review [phase] [reviewer]");

    // 2. Quick prompt chip populates /status
    const statusChip = await screen.findByTestId("chat-chip-status");
    fireEvent.click(statusChip);
    expect(input.value).toBe("/status");

    // 3. @mention handoff popup
    fireEvent.change(input, { target: { value: "Ask @orca.r" } });
    expect(screen.getByTestId("composer-mention-popover")).toBeTruthy();
    fireEvent.click(screen.getByTestId("mention-bot-orca.reviewer"));
    expect(input.value).toBe("Ask @orca.reviewer ");

    // 4. Quote button populates quoted context chip
    const quoteBtn = (await screen.findAllByTestId("chat-quote-msg"))[0];
    fireEvent.click(quoteBtn);
    expect(screen.getByTestId("ai-quoted-context").textContent).toContain("Checklist thực thi");

    // 5. /clear empties local chat transcript
    fireEvent.change(input, { target: { value: "/clear" } });
    fireEvent.keyDown(input, { key: "Escape" });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
    expect(await screen.findByText(/Đã dọn sạch nhật ký chat phiên/)).toBeTruthy();
  });

  it("keeps /clear wiped across server refresh, blocks invalid slash commands, triggers real /review, and routes @mention handoffs", async () => {
    const { sendChatStream, triggerPeerReview } = await import("@/lib/session");
    const sendChatStreamMock = vi.mocked(sendChatStream);
    const triggerPeerReviewMock = vi.mocked(triggerPeerReview);
    sendChatStreamMock.mockReset();
    triggerPeerReviewMock.mockReset();

    triggerPeerReviewMock.mockResolvedValueOnce({
      ok: true,
      ticketId: "tk-gate-1",
      phaseKey: "impl",
      reviewer: "orca.reviewer",
      status: "passed",
      score: 96,
      criteria: [],
      summary: "Kiểm thử và invariants đạt chuẩn.",
    });

    sendChatStreamMock.mockImplementationOnce(async (_sid, _text, onDelta) => {
      onDelta("Đã rà soát bảo mật xong.");
      return { ok: true, mode: "orca", reply: "Đã rà soát bảo mật xong." };
    });

    const bot: BotBubble = {
      id: "bot-c2",
      name: "Cluster2 Bot",
      kind: "chat",
      repo: "agentos",
      status: "idle",
      bound: true,
      sessions: [{ sessionId: "sess-c2", repo: "agentos", status: "idle", kind: "chat" }],
    };

    getChatMock.mockResolvedValue({
      sessionId: "sess-c2",
      state: "idle",
      messages: [
        { who: "worker", text: "Old server message before clear", ts: "2026-12-31T01:00:00Z" },
      ],
    });

    const { rerender } = render(
      <SessionPanel
        bot={bot}
        panelMode
        refreshTrigger={0}
        onClose={() => undefined}
        gates={[
          {
            gateId: "g-1",
            runId: "run-c2",
            taskId: "task-c2",
            ticketId: "tk-gate-1",
            botId: "bot-c2",
            botName: "Cluster2 Bot",
            question: "Approve plan?",
            options: ["Approve", "Reject"],
            createdAt: "2026-12-31T01:00:00Z",
          },
        ]}
        sentGateIds={new Set()}
        gateDeliveries={{}}
        onResolveGate={async () => undefined}
        onOpenTicket={() => undefined}
      />,
    );

    expect(await screen.findByText("Old server message before clear")).toBeTruthy();
    const input = screen.getByTestId("chat-input") as HTMLTextAreaElement;

    // 1. /clear must stay cleared even when getChat re-runs with the same server transcript
    fireEvent.change(input, { target: { value: "/clear" } });
    fireEvent.keyDown(input, { key: "Escape" });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
    expect(await screen.findByText(/Đã dọn sạch nhật ký chat phiên/)).toBeTruthy();

    rerender(
      <SessionPanel
        bot={bot}
        panelMode
        refreshTrigger={1}
        onClose={() => undefined}
        gates={[
          {
            gateId: "g-1",
            runId: "run-c2",
            taskId: "task-c2",
            ticketId: "tk-gate-1",
            botId: "bot-c2",
            botName: "Cluster2 Bot",
            question: "Approve plan?",
            options: ["Approve", "Reject"],
            createdAt: "2026-12-31T01:00:00Z",
          },
        ]}
        sentGateIds={new Set()}
        gateDeliveries={{}}
        onResolveGate={async () => undefined}
        onOpenTicket={() => undefined}
      />,
    );

    await waitFor(() => {
      expect(screen.queryByText("Old server message before clear")).toBeNull();
    });

    // 2. Invalid /gate syntax & missing /retry or unknown command must NOT be sent as chat
    fireEvent.change(input, { target: { value: "/gate invalid_op" } });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
    expect(await screen.findByText(/Cú pháp \/gate không hợp lệ/)).toBeTruthy();

    fireEvent.change(input, { target: { value: "/retry" } });
    fireEvent.keyDown(input, { key: "Escape" });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
    expect(await screen.findByText(/Không có task lỗi hoặc bị chặn/)).toBeTruthy();

    fireEvent.change(input, { target: { value: "/unknowncmd" } });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
    expect(await screen.findByText(/Lệnh không được hỗ trợ: \/unknowncmd/)).toBeTruthy();
    expect(sendChatStreamMock).not.toHaveBeenCalled();

    // 3. /review calls triggerPeerReview directly on the linked ticket
    fireEvent.change(input, { target: { value: "/review impl orca.reviewer" } });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
    await waitFor(() => {
      expect(triggerPeerReviewMock).toHaveBeenCalledWith("tk-gate-1", {
        phase: "impl",
        reviewer: "orca.reviewer",
      });
    });
    expect(await screen.findByText(/96\/100/)).toBeTruthy();

    // 4. Leading @mention routes message to target bot's session
    fireEvent.change(input, { target: { value: "@orca.reviewer Kiểm tra auth" } });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
    await waitFor(() => {
      expect(sendChatStreamMock).toHaveBeenCalledWith(
        "orca.reviewer",
        "[Handoff từ Cluster2 Bot]: Kiểm tra auth",
        expect.any(Function),
      );
    });
    expect(await screen.findByText(/Đã rà soát bảo mật xong\./)).toBeTruthy();
  });
});

