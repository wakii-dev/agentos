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
  forceDispatchTask: vi.fn(),
  getChat: getChatMock,
  retryTask: vi.fn(),
  sendChat: vi.fn(),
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

  it("supports Shift+Enter newline without sending and attaches prefillText as non-destructive quote chip", async () => {
    const { sendChat } = await import("@/lib/session");
    const sendChatMock = vi.mocked(sendChat);
    sendChatMock.mockClear();
    sendChatMock.mockResolvedValue({ ok: true } as never);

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
    expect(sendChatMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("trigger-prefill"));
    expect(screen.getByTestId("ai-quoted-context").textContent).toContain("BA chốt chọn Option A");
    expect(input.value).toBe("Dòng ghi chú đang gõ");

    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
    await waitFor(() => {
      expect(sendChatMock).toHaveBeenCalledTimes(1);
    });
    expect(sendChatMock).toHaveBeenCalledWith(
      "sess-01",
      "BA chốt chọn Option A\n\nDòng ghi chú đang gõ",
    );
    expect(screen.queryByTestId("ai-quoted-context")).toBeNull();
  });
});

