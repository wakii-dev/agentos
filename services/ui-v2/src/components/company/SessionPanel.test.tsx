import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { render, waitFor } from "@testing-library/react";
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
    spec: "- [ ] Add unit test",
    status: "running",
    deps: [],
    result: null,
    runId: "run-1",
    botId: "bot-alpha",
  },
];

vi.mock("@/lib/session", () => ({
  cancelTask: vi.fn(),
  dispatchTask: vi.fn(),
  fetchBotTasks: vi.fn(async () => sampleTasks),
  fetchChatHistory: vi.fn(async () => []),
  forceDispatchTask: vi.fn(),
  getChat: vi.fn(async () => ({ sessionId: "sess-01", state: "working", messages: [] })),
  retryTask: vi.fn(),
  sendChat: vi.fn(),
  updateTask: vi.fn(),
}));

describe("SessionPanel", () => {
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
});
