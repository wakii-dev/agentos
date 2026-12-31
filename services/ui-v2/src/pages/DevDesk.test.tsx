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

describe("DevDesk OS & terminal safety", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    window.localStorage.clear();
    fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url.includes("/company/tasks")) return jsonResponse({ tasks: [] });
      if (url.includes("/me/tasks")) return jsonResponse({ tasks: [] });
      if (url.includes("/tickets")) return jsonResponse({ tickets: [] });
      if (url.includes("/vr-desk/profile")) return jsonResponse({ profile: null });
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

  it("always opens Desk OS directly without requiring WebGL", async () => {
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
    expect(screen.getByTestId("dev-desk-view")).toBeTruthy();
    expect(screen.getByTestId("vr-desk-viewport")).toBeTruthy();
    expect(screen.getByTestId("desk-os-workspace")).toBeTruthy();
    expect(screen.getByTestId("desk-os-home-screen")).toBeTruthy();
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
});
