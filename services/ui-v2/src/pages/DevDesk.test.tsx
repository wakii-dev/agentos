import { useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DevDesk } from "@/pages/DevDesk";
import { SessionPanel } from "@/components/company/SessionPanel";
import { DEFAULT_DESK_STATE, type DeskState } from "@/lib/devDesk";
import type { BotBubble } from "@/lib/companyTypes";
import type { Me } from "@/lib/session";

const mockMe: Me = {
  email: "dev@agentos.local",
  role: "member",
};

const sampleBots: BotBubble[] = [
  {
    id: "bot-alpha",
    name: "alpha-dev",
    kind: "chat",
    repo: "repo-web",
    status: "working",
    sessions: [
      {
        sessionId: "sess-alpha",
        kind: "chat",
        repo: "repo-web",
        status: "working",
      },
    ],
  },
  {
    id: "bot-term",
    name: "term-worker",
    kind: "terminal",
    repo: "repo-api",
    status: "working",
    sessions: [
      {
        sessionId: "term_123",
        kind: "terminal",
        repo: "repo-api",
        status: "working",
      },
    ],
  },
];

function jsonResponse(body: unknown, status = 200) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
    text: () => Promise.resolve(JSON.stringify(body)),
  } as Response);
}

describe("DevDesk multi-panel & terminal safety", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url.includes("/company/tasks")) return jsonResponse({ tasks: [] });
      if (url.includes("/me/tasks")) return jsonResponse({ tasks: [] });
      if (url.includes("/tickets")) return jsonResponse({ tickets: [] });
      if (url.includes("/bots/") && url.includes("/tasks")) return jsonResponse({ tasks: [] });
      if (url.includes("/chat/") && (!init || !init.method || init.method === "GET")) {
        return jsonResponse({
          sessionId: url.includes("term_123") ? "term_123" : "sess-alpha",
          kind: url.includes("term_123") ? "terminal" : "claude",
          state: "working",
          text: url.includes("term_123") ? "$ npm test" : "Ready",
          messages: [],
        });
      }
      if (url.includes("/chat/") && init?.method === "POST") {
        return jsonResponse({ ok: true });
      }
      return jsonResponse({});
    });
    vi.stubGlobal("fetch", fetchMock);
  });

  it("opens multiple panels, pins, maximizes, and closes cleanly inside DevDesk", async () => {
    function Harness() {
      const [deskState, setDeskState] = useState<DeskState>({
        ...DEFAULT_DESK_STATE,
        pinnedBotIds: ["bot-alpha", "bot-term"],
        panels: [],
      });
      return (
        <DevDesk
          me={mockMe}
          bots={sampleBots}
          gates={[]}
          findings={[]}
          sentGateIds={new Set()}
          gateDeliveries={{}}
          sessionToBotId={new Map()}
          deskState={deskState}
          onChangeDeskState={(updater) => setDeskState((prev) => updater(prev))}
          onResolveGate={vi.fn(async () => undefined)}
          onOpenTicket={vi.fn()}
          onJump3D={vi.fn()}
          onJumpMap={vi.fn()}
          onOpenSelfHeal={vi.fn()}
        />
      );
    }

    render(<Harness />);
    expect(screen.getByTestId("desk-empty-panels")).toBeTruthy();

    // Header search bar & quick status filter narrow visible bots immediately
    expect(screen.getByTestId("desk-header-filter-bar")).toBeTruthy();
    expect(screen.getByTestId("desk-bot-bot-alpha")).toBeTruthy();
    expect(screen.getByTestId("desk-bot-bot-term")).toBeTruthy();

    fireEvent.change(screen.getByTestId("desk-search-input"), { target: { value: "term-worker" } });
    expect(screen.queryByTestId("desk-bot-bot-alpha")).toBeNull();
    expect(screen.getByTestId("desk-bot-bot-term")).toBeTruthy();

    fireEvent.click(screen.getByTestId("desk-filter-reset"));
    expect(screen.getByTestId("desk-bot-bot-alpha")).toBeTruthy();
    expect(screen.getByTestId("desk-bot-bot-term")).toBeTruthy();

    fireEvent.click(screen.getByTestId("desk-status-filter-failed"));
    expect(screen.getByTestId("desk-bots-empty")).toBeTruthy();

    fireEvent.click(screen.getByTestId("desk-status-filter-all"));
    expect(screen.getByTestId("desk-bot-bot-alpha")).toBeTruthy();

    // Switching layout toolbar updates empty preview grid immediately even with 0 panels open
    fireEvent.click(screen.getByTestId("desk-layout-1"));
    expect(screen.getByTestId("desk-empty-preview-grid").className).toContain("mode-1");
    fireEvent.click(screen.getByTestId("desk-layout-4"));
    expect(screen.getByTestId("desk-empty-preview-grid").className).toContain("mode-4");
    expect(screen.getByTestId("desk-empty-slot-4")).toBeTruthy();
    fireEvent.click(screen.getByTestId("desk-layout-2"));
    expect(screen.getByTestId("desk-empty-preview-grid").className).toContain("mode-2");

    fireEvent.click(screen.getByTestId("desk-bot-open-bot-alpha"));
    await waitFor(() => {
      expect(screen.getByTestId("desk-panel-grid")).toBeTruthy();
    });

    // Header layout toolbar switches immediately between 2, 3, and 4 panel grids with empty slots
    expect(screen.getByTestId("desk-header")).toBeTruthy();
    expect(screen.getByTestId("desk-layout-toolbar")).toBeTruthy();

    fireEvent.click(screen.getByTestId("desk-layout-3"));
    expect(screen.getByTestId("desk-panel-grid").className).toContain("mode-3");
    expect(screen.getByTestId("desk-empty-slot-2")).toBeTruthy();
    expect(screen.getByTestId("desk-empty-slot-3")).toBeTruthy();

    fireEvent.click(screen.getByTestId("desk-layout-4"));
    expect(screen.getByTestId("desk-panel-grid").className).toContain("mode-4");
    expect(screen.getByTestId("desk-empty-slot-4")).toBeTruthy();

    fireEvent.click(screen.getByTestId("desk-layout-2"));
    expect(screen.getByTestId("desk-panel-grid").className).toContain("mode-2");
    expect(screen.queryByTestId("desk-empty-slot-3")).toBeNull();

    // Save current layout preset directly from header toolbar and inspect saved preset menu
    fireEvent.click(screen.getByTestId("desk-save-layout-btn"));
    fireEvent.click(screen.getByTestId("desk-presets-btn"));
    expect(screen.getByTestId("desk-presets-menu")).toBeTruthy();
    expect(screen.getAllByTestId(/^desk-preset-item-/).length).toBe(1);
    fireEvent.click(screen.getByTestId("desk-presets-btn"));

    fireEvent.click(screen.getByTestId("desk-slot-2-bot-bot-term"));
    await waitFor(() => {
      expect(screen.getAllByTestId(/^desk-panel-p-/).length).toBe(2);
    });

    const panelEls = screen.getAllByTestId(/^desk-panel-p-/);
    const firstPanelId = panelEls[0].getAttribute("data-testid")!.replace("desk-panel-", "");
    fireEvent.click(screen.getByTestId(`desk-panel-pin-${firstPanelId}`));
    fireEvent.click(screen.getByTestId(`desk-panel-max-${firstPanelId}`));
    fireEvent.click(screen.getByTestId(`desk-panel-max-${firstPanelId}`));
    fireEvent.click(screen.getByTestId(`desk-panel-close-${firstPanelId}`));

    await waitFor(() => {
      expect(screen.getAllByTestId(/^desk-panel-p-/).length).toBe(1);
    });
  });

  it("shows live terminal warning and requires inline confirmation before sending risky commands", async () => {
    render(
      <SessionPanel
        bot={sampleBots[1]}
        panelMode
        gates={[]}
        sentGateIds={new Set()}
        onResolveGate={vi.fn(async () => undefined)}
        onClose={vi.fn()}
      />,
    );

    const input = await screen.findByTestId("terminal-input");
    expect(screen.getByTestId("terminal-live-warning")).toBeTruthy();

    // Risky command triggers inline confirmation box instead of immediate POST
    fireEvent.change(input, { target: { value: "rm -rf ./tmp-cache" } });
    fireEvent.click(screen.getByTestId("terminal-send-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("terminal-confirm-box")).toBeTruthy();
    });

    const postCallsBefore = fetchMock.mock.calls.filter(
      (call) => typeof call[0] === "string" && call[0].includes("/chat/") && call[1]?.method === "POST",
    );
    expect(postCallsBefore.length).toBe(0);

    // Confirming sends the command via POST /chat/term_123
    fireEvent.click(screen.getByTestId("terminal-confirm-send"));
    await waitFor(() => {
      const postCallsAfter = fetchMock.mock.calls.filter(
        (call) => typeof call[0] === "string" && call[0].includes("/chat/term_123") && call[1]?.method === "POST",
      );
      expect(postCallsAfter.length).toBe(1);
      expect(JSON.parse(postCallsAfter[0][1].body as string)).toEqual({ text: "rm -rf ./tmp-cache" });
    });
  });

  it("supports alert badges, overflow menu, split resizer, broadcast risky confirmation, and keyboard shortcuts", async () => {
    function Harness() {
      const [deskState, setDeskState] = useState<DeskState>({
        ...DEFAULT_DESK_STATE,
        layoutMode: "2",
        pinnedBotIds: ["bot-alpha", "bot-term"],
        panels: [
          {
            panelId: "p-1",
            botId: "bot-alpha",
            sessionId: "sess-alpha",
            focusTaskId: null,
            ticketId: null,
            pinned: false,
            paused: false,
            scrollTop: 0,
          },
          {
            panelId: "p-2",
            botId: "bot-term",
            sessionId: "term_123",
            focusTaskId: null,
            ticketId: null,
            pinned: false,
            paused: false,
            scrollTop: 0,
          },
        ],
        activePanelId: "p-1",
      });
      return (
        <DevDesk
          me={mockMe}
          bots={sampleBots}
          gates={[
            {
              gateId: "g-1",
              runId: "run-1",
              taskId: null,
              botId: "bot-alpha",
              botName: "alpha-dev",
              question: "Approve deploy?",
              options: ["approve"],
              createdAt: new Date().toISOString(),
            },
          ]}
          findings={[]}
          sentGateIds={new Set()}
          gateDeliveries={{}}
          sessionToBotId={new Map()}
          deskState={deskState}
          onChangeDeskState={(updater) => setDeskState((prev) => updater(prev))}
          onResolveGate={vi.fn(async () => undefined)}
          onOpenTicket={vi.fn()}
          onJump3D={vi.fn()}
          onJumpMap={vi.fn()}
          onOpenSelfHeal={vi.fn()}
        />
      );
    }

    render(<Harness />);

    // Gate alert badge renders on panel p-1 & split resizer is visible in mode-2
    expect(screen.getByTestId("desk-panel-alert-p-1")).toBeTruthy();
    expect(screen.getByTestId("desk-split-resizer")).toBeTruthy();

    // Compact icon overflow menu opens cleanly
    fireEvent.click(screen.getByTestId("desk-panel-menu-p-1"));
    expect(screen.getByTestId("desk-panel-menu-pop-p-1")).toBeTruthy();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("desk-panel-menu-pop-p-1")).toBeNull();

    // Save preset shows default badge
    fireEvent.click(screen.getByTestId("desk-save-layout-btn"));
    expect(screen.getByTestId("desk-default-preset-badge")).toBeTruthy();

    // Broadcast command bar requires confirmation for risky terminal commands
    fireEvent.click(screen.getByTestId("desk-broadcast-toggle"));
    expect(screen.getByTestId("desk-broadcast-bar")).toBeTruthy();
    fireEvent.change(screen.getByTestId("desk-broadcast-input"), { target: { value: "rm -rf ./tmp" } });
    fireEvent.click(screen.getByTestId("desk-broadcast-send-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("desk-broadcast-confirm-box")).toBeTruthy();
    });
    fireEvent.click(screen.getByTestId("desk-broadcast-confirm-send"));
    await waitFor(() => {
      const postCalls = fetchMock.mock.calls.filter(
        (call) => typeof call[0] === "string" && call[0].includes("/chat/") && call[1]?.method === "POST",
      );
      expect(postCalls.length).toBe(2);
    });

    // Keyboard shortcuts: '/' focuses search, Shift+Alt+W closes active panel
    fireEvent.keyDown(window, { key: "/" });
    expect(document.activeElement).toBe(screen.getByTestId("desk-search-input"));
    fireEvent.keyDown(window, { key: "Escape" });

    fireEvent.keyDown(window, { key: "W", altKey: true, shiftKey: true });
    await waitFor(() => {
      expect(screen.getAllByTestId(/^desk-panel-p-/).length).toBe(1);
    });
  });
});
