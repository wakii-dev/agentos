import { EventEmitter } from "node:events";
import type { IncomingMessage, ServerResponse } from "node:http";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { BotBubble } from "@/lib/companyTypes";
import type { BotDefinition } from "@/lib/session";

const mockSession = vi.hoisted(() => {
  const sampleBot: BotDefinition = {
    id: "bot.reviewer",
    name: "Peer Reviewer",
    role: "reviewer",
    domains: ["security", "qa"],
    agentCli: "codex",
    model: "gpt-5-codex",
    effort: "high",
    kind: "chat",
    maxConcurrency: 2,
    autoSpawn: true,
    systemPrompt: "Thẩm định độc lập diff và test trước Gate.",
    defaultWorktree: "",
    environment: null,
    draining: false,
    enabled: true,
    online: true,
    createdAt: "2027-01-01T00:00:00.000Z",
    updatedAt: "2027-01-01T00:00:00.000Z",
    scorecard: {
      completed: 7,
      failed: 1,
      active: 1,
      queued: 0,
      blockedCount: 0,
      reviewsTotal: 5,
      reviewsPassed: 4,
      passRate: 80,
      avgCycleSec: 42,
    },
  };

  return {
    sampleBot,
    fetchBotRegistry: vi.fn(),
    seedBotTemplates: vi.fn(),
    upsertBotDefinition: vi.fn(),
    deleteBotDefinition: vi.fn(),
    spawnBotSession: vi.fn(),
    drainBot: vi.fn(),
    fetchBotScorecard: vi.fn(),
    fetchOrcaSettings: vi.fn(),
    fetchOrcaRepos: vi.fn(),
    fetchOrcaBots: vi.fn(),
    fetchOrcaEnvironments: vi.fn(),
    patchOrcaSettings: vi.fn(),
    launchBot: vi.fn(),
    getChat: vi.fn(),
    fetchBotTasks: vi.fn(),
    fetchChatHistory: vi.fn(),
    updateTask: vi.fn(),
  };
});

vi.mock("@/lib/session", () => mockSession);
vi.mock("@/lib/liveEvents", () => ({
  subscribeLiveEvents: () => () => undefined,
}));

import { BotDetail } from "@/components/company/BotDetail";
import { BotSettings } from "@/components/company/BotSettings";
// @ts-expect-error -- mockApi.mjs is untyped ESM Node middleware
import { createMockApiMiddleware } from "../../../mockApi.mjs";

function invokeMiddleware(
  mw: ReturnType<typeof createMockApiMiddleware>,
  method: string,
  url: string,
  body?: unknown,
): Promise<{ status: number; json: Record<string, unknown> }> {
  return new Promise((resolve, reject) => {
    const req = new EventEmitter() as IncomingMessage & EventEmitter;
    req.method = method;
    req.url = url;
    req.headers = {
      "content-type": "application/json",
      cookie: "",
    };

    const chunks: Buffer[] = [];
    let statusCode = 200;
    const res = {
      statusCode: 200,
      setHeader: vi.fn(),
      writeHead: vi.fn((code: number) => {
        statusCode = code;
        res.statusCode = code;
      }),
      write: vi.fn((chunk: string | Buffer) => {
        chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
        return true;
      }),
      end: vi.fn((chunk?: string | Buffer) => {
        if (chunk) chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
        const raw = Buffer.concat(chunks).toString("utf8");
        try {
          resolve({ status: statusCode, json: raw ? (JSON.parse(raw) as Record<string, unknown>) : {} });
        } catch (err) {
          reject(err);
        }
      }),
    } as unknown as ServerResponse;

    mw(req, res, () => reject(new Error(`Unhandled route ${method} ${url}`)));
    process.nextTick(() => {
      if (body !== undefined) {
        req.emit("data", Buffer.from(JSON.stringify(body)));
      }
      req.emit("end");
    });
  });
}

describe("AgentOS Bot System", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockSession.fetchOrcaSettings.mockResolvedValue({
      settings: {},
      schema: {},
      knownAgents: ["claude", "codex"],
      orcaAlive: false,
    });
    mockSession.fetchOrcaRepos.mockResolvedValue([]);
    mockSession.fetchOrcaBots.mockResolvedValue([]);
    mockSession.fetchOrcaEnvironments.mockResolvedValue([]);
    mockSession.fetchBotRegistry.mockResolvedValue({
      bots: [mockSession.sampleBot],
      templates: [
        {
          id: "bot.reviewer",
          name: "Peer Reviewer",
          role: "reviewer",
          domains: ["security", "qa"],
          agentCli: "codex",
          model: "gpt-5-codex",
          effort: "high",
          kind: "chat",
          maxConcurrency: 2,
          autoSpawn: true,
          systemPrompt: "Review PRs",
        },
      ],
    });
    mockSession.seedBotTemplates.mockResolvedValue({ ok: true, created: [mockSession.sampleBot], total: 1 });
    mockSession.upsertBotDefinition.mockImplementation(async (payload: Partial<BotDefinition>) => ({
      ...mockSession.sampleBot,
      ...payload,
      id: payload.id || "bot.custom",
      name: payload.name || "Custom Bot",
    }));
    mockSession.spawnBotSession.mockResolvedValue({ ok: true, botId: "bot.reviewer", sessionId: "bot.reviewer", mode: "standby" });
    mockSession.drainBot.mockResolvedValue({ ok: true, botId: "bot.reviewer", draining: true, bot: { ...mockSession.sampleBot, draining: true } });
    mockSession.getChat.mockResolvedValue({ botId: "bot.reviewer", title: "Peer Reviewer", kind: "chat", state: "idle", repo: "agentos" });
    mockSession.fetchBotTasks.mockResolvedValue([]);
    mockSession.fetchChatHistory.mockResolvedValue([]);
    mockSession.fetchBotScorecard.mockResolvedValue({
      botId: "bot.reviewer",
      scorecard: mockSession.sampleBot.scorecard,
      blueprint: mockSession.sampleBot,
    });
  });

  it("renders Bot Fleet Studio in BotSettings, seeds templates, saves blueprints, spawns, and drains", async () => {
    render(<BotSettings />);

    await waitFor(() => {
      expect(screen.getByTestId("registry-bot-bot.reviewer")).toBeTruthy();
    });
    expect(screen.getByTestId("registry-scorecard-bot.reviewer").textContent).toContain("80%");

    fireEvent.click(screen.getByTestId("seed-bot-templates-btn"));
    await waitFor(() => {
      expect(mockSession.seedBotTemplates).toHaveBeenCalledTimes(1);
    });

    fireEvent.click(screen.getByTestId("bot-spawn-bot.reviewer"));
    await waitFor(() => {
      expect(mockSession.spawnBotSession).toHaveBeenCalledWith("bot.reviewer");
    });

    fireEvent.click(screen.getByTestId("bot-drain-bot.reviewer"));
    await waitFor(() => {
      expect(mockSession.drainBot).toHaveBeenCalledWith("bot.reviewer", true);
    });

    fireEvent.click(screen.getByTestId("new-bot-blueprint-btn"));
    const form = screen.getByTestId("bot-blueprint-form");
    expect(form).toBeTruthy();
    fireEvent.change(screen.getByTestId("bp-name-input"), { target: { value: "Security Sentinel" } });
    fireEvent.change(screen.getByTestId("bp-role-select"), { target: { value: "reviewer" } });
    fireEvent.click(screen.getByTestId("bp-save-btn"));

    await waitFor(() => {
      expect(mockSession.upsertBotDefinition).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "Security Sentinel",
          role: "reviewer",
        }),
      );
    });
  });

  it("supports Blueprint editing, Spawn/Drain, and Scorecard metrics inside BotDetail", async () => {
    const bot: BotBubble = {
      id: "bot.reviewer",
      name: "Peer Reviewer",
      kind: "chat",
      repo: "agentos",
      status: "idle",
      role: "reviewer",
      domains: ["security", "qa"],
      scorecard: mockSession.sampleBot.scorecard,
    };

    render(<BotDetail botId="bot.reviewer" bot={bot} onClose={vi.fn()} />);

    fireEvent.click(screen.getByTestId("botd-tab-blueprint"));
    await waitFor(() => {
      expect(mockSession.fetchBotScorecard).toHaveBeenCalledWith("bot.reviewer");
    });
    expect(screen.getByTestId("bot-blueprint-panel")).toBeTruthy();

    fireEvent.click(screen.getByTestId("botd-bp-save"));
    await waitFor(() => {
      expect(mockSession.upsertBotDefinition).toHaveBeenCalledWith(
        expect.objectContaining({
          id: "bot.reviewer",
          role: "reviewer",
        }),
      );
    });

    fireEvent.click(screen.getByTestId("botd-bp-spawn"));
    await waitFor(() => {
      expect(mockSession.spawnBotSession).toHaveBeenCalledWith("bot.reviewer");
    });

    fireEvent.click(screen.getByTestId("botd-bp-drain"));
    await waitFor(() => {
      expect(mockSession.drainBot).toHaveBeenCalledWith("bot.reviewer", true);
    });

    fireEvent.click(screen.getByTestId("botd-tab-scorecard"));
    const scPanel = screen.getByTestId("bot-scorecard-panel");
    expect(scPanel.textContent).toContain("80%");
    expect(scPanel.textContent).toContain("42s");
  });

  it("handles Bot Registry CRUD, Context Packet injection, and conflict-free Peer Review in mockApi", async () => {
    const mw = createMockApiMiddleware(null, null);

    // 1. Seed starter role templates
    const seeded = await invokeMiddleware(mw, "POST", "/api/bots/registry/seed-templates", {});
    expect(seeded.status).toBe(200);
    expect(Number(seeded.json.total)).toBeGreaterThanOrEqual(5);

    // 2. Drain reviewer or fetch registry with scorecards
    const registryRes = await invokeMiddleware(mw, "GET", "/api/bots/registry");
    expect(registryRes.status).toBe(200);
    const botsList = registryRes.json.bots as BotDefinition[];
    expect(botsList.some((b) => b.id === "bot.implementer")).toBe(true);
    expect(botsList.some((b) => b.id === "bot.reviewer")).toBe(true);

    // 3. Create task assigned to bot.implementer -> verifies [AgentOS Context Packet] injection
    const taskRes = await invokeMiddleware(mw, "POST", "/api/company/tasks", {
      botId: "bot.implementer",
      title: "Build AgentOS API",
      spec: "Implement bot registry routes cleanly.",
    });
    expect(taskRes.status).toBe(200);
    const createdTaskObj = taskRes.json.task as { taskId?: string };
    expect(createdTaskObj.taskId).toBeTruthy();

    const tasksListRes = await invokeMiddleware(mw, "GET", "/api/company/tasks");
    expect(tasksListRes.status).toBe(200);
    const storedTask = (tasksListRes.json.tasks as Array<{ taskId: string; spec?: string }>).find(
      (t) => t.taskId === createdTaskObj.taskId,
    );
    expect(storedTask?.spec).toContain("[AgentOS Context Packet]");
    expect(storedTask?.spec).toContain("Role: implementer");

    // 4. Create ticket & run Peer Review on a phase owned by bot.implementer -> reviewer must NOT be bot.implementer
    const ticketRes = await invokeMiddleware(mw, "POST", "/api/harness/tickets", {
      title: "Add Bot Scorecard",
      route: "quickfix",
      botId: "bot.implementer",
    });
    expect(ticketRes.status).toBe(200);
    const ticketId = String(ticketRes.json.ticketId);

    const reviewRes = await invokeMiddleware(mw, "POST", `/api/harness/tickets/${ticketId}/peer-review`, {
      phase: "shape",
    });
    expect(reviewRes.status).toBe(200);
    expect(reviewRes.json.phaseKey).toBe("shape");
    expect(reviewRes.json.reviewer).toBe("bot.reviewer");
    expect(reviewRes.json.reviewer).not.toBe("bot.implementer");

    // 5. Toggle drain state via API
    const drainRes = await invokeMiddleware(mw, "POST", "/api/bots/bot.architect/drain", { draining: true });
    expect(drainRes.status).toBe(200);
    expect(drainRes.json.draining).toBe(true);
  });
});
