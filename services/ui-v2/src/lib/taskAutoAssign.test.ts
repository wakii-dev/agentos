import { describe, expect, it } from "vitest";
import type { BotBubble, BotTask } from "@/lib/companyTypes";
import {
  BOT_DOMAIN_OVERRIDES_KEY,
  calculateBotLoad,
  calculateExpertiseMatch,
  clearBotDomainOverride,
  detectBotDomains,
  detectDomainsFromText,
  loadBotDomainOverrides,
  pickBestBotForTask,
  planBatchAutoAssignment,
  rankBotsForTask,
  toggleBotDomainOverride,
} from "./taskAutoAssign";

describe("taskAutoAssign", () => {
  const frontendBot: BotBubble = {
    id: "bot-fe",
    name: "Frontend UI Specialist",
    kind: "chat",
    repo: "services/ui-v2",
    status: "idle",
  };

  const backendBot: BotBubble = {
    id: "bot-be",
    name: "Backend API Worker",
    kind: "chat",
    repo: "services/api",
    status: "working",
  };

  const devopsBot: BotBubble = {
    id: "bot-ops",
    name: "DevOps Docker Runner",
    kind: "terminal",
    repo: "infra",
    status: "idle",
  };

  it("detects technical domains from task text", () => {
    expect(detectDomainsFromText("Fix React button modal layout with Tailwind CSS")).toContain("frontend");
    expect(detectDomainsFromText("Create FastAPI endpoint with JWT auth and router")).toContain("backend");
    expect(detectDomainsFromText("Run postgres migration and update SQL schema")).toContain("database");
    expect(detectDomainsFromText("Deploy kubernetes docker image via CI pipeline")).toContain("devops");
    expect(detectDomainsFromText("Write vitest unit test coverage for desk")).toContain("qa");
  });

  it("identifies bot technical domains based on name, repo, and kind", () => {
    expect(detectBotDomains(frontendBot)).toContain("frontend");
    expect(detectBotDomains(backendBot)).toContain("backend");
    expect(detectBotDomains(devopsBot)).toContain("devops");
  });

  it("computes accurate bot load score and human-readable load labels", () => {
    const companyTasks: BotTask[] = [
      {
        taskId: "t-1",
        title: "Task 1",
        spec: "spec",
        status: "active",
        deps: [],
        result: null,
        runId: null,
        botId: "bot-be",
      },
      {
        taskId: "t-2",
        title: "Task 2",
        spec: "spec",
        status: "queued",
        deps: [],
        result: null,
        runId: null,
        botId: "bot-be",
      },
    ];

    const idleLoad = calculateBotLoad(frontendBot, companyTasks);
    expect(idleLoad.loadScore).toBe(100);
    expect(idleLoad.activeCount).toBe(0);
    expect(idleLoad.loadLabel).toContain("Rảnh");

    const busyLoad = calculateBotLoad(backendBot, companyTasks);
    expect(busyLoad.activeCount).toBe(1);
    expect(busyLoad.queuedCount).toBe(1);
    expect(busyLoad.loadScore).toBeLessThan(100);

    const blockedBot: BotBubble = {
      ...devopsBot,
      id: "bot-blocked",
      status: "blocked",
    };
    const blockedLoad = calculateBotLoad(blockedBot, companyTasks);
    expect(blockedLoad.isBlocked).toBe(true);
    expect(blockedLoad.loadScore).toBeLessThanOrEqual(25);
    expect(blockedLoad.loadLabel).toContain("Bị chặn");
  });

  it("scores expertise match correctly by tech domain", () => {
    const uiTask = {
      title: "Cải thiện giao diện React modal",
      spec: "Thêm Tailwind CSS button và responsive layout",
    };
    const feMatch = calculateExpertiseMatch(uiTask, frontendBot);
    const beMatch = calculateExpertiseMatch(uiTask, backendBot);

    expect(feMatch.score).toBeGreaterThan(beMatch.score);
    expect(feMatch.matchedDomains).toContain("frontend");
  });

  it("ranks bots balancing technical expertise and current workload", () => {
    const uiTask: BotTask = {
      taskId: "task-ui-1",
      title: "Tối ưu hóa UI React Header",
      spec: "Chỉnh sửa CSS component",
      status: "queued",
      deps: [],
      result: null,
      runId: null,
    };

    const ranked = rankBotsForTask(uiTask, [frontendBot, backendBot, devopsBot]);
    expect(ranked[0].bot.id).toBe("bot-fe");
    expect(ranked[0].compositeScore).toBeGreaterThan(ranked[1].compositeScore);
    expect(ranked[0].reason).toContain("Chuyên môn khớp");

    const best = pickBestBotForTask(uiTask, [frontendBot, backendBot, devopsBot]);
    expect(best?.bot.id).toBe("bot-fe");

    // If frontend bot is blocked, system picks the next best available bot
    const blockedFeBot: BotBubble = { ...frontendBot, status: "blocked" };
    const rankedWithBlocked = rankBotsForTask(uiTask, [blockedFeBot, backendBot, devopsBot]);
    expect(rankedWithBlocked[0].bot.id).not.toBe("bot-fe");
  });

  it("plans batch auto-assignment and balances load across multiple tasks", () => {
    const tasks: BotTask[] = [
      {
        taskId: "t-fe-1",
        title: "Tạo form React",
        spec: "Giao diện Tailwind",
        status: "queued",
        deps: [],
        result: null,
        runId: null,
      },
      {
        taskId: "t-ops-1",
        title: "Build Docker container",
        spec: "Kubernetes yaml deploy",
        status: "queued",
        deps: [],
        result: null,
        runId: null,
      },
    ];

    const plan = planBatchAutoAssignment(tasks, [frontendBot, devopsBot]);
    expect(plan).toHaveLength(2);
    expect(plan[0].recommendation.bot.id).toBe("bot-fe");
    expect(plan[1].recommendation.bot.id).toBe("bot-ops");
  });

  it("supports manual domain specialization overrides and clearing back to auto", () => {
    window.localStorage.removeItem(BOT_DOMAIN_OVERRIDES_KEY);

    const idleBackendBot: BotBubble = { ...backendBot, status: "idle" };
    // Override idleBackendBot to also specialize in frontend
    toggleBotDomainOverride(idleBackendBot, "frontend");
    expect(loadBotDomainOverrides()[idleBackendBot.id]).toContain("frontend");
    expect(detectBotDomains(idleBackendBot)).toContain("frontend");

    const uiTask: BotTask = {
      taskId: "t-override-ui",
      title: "Build React modal layout",
      spec: "Tailwind UI styling",
      status: "queued",
      deps: [],
      result: null,
      runId: null,
    };
    // Both bots are idle; manual frontend specialization boosts idleBackendBot above devopsBot
    const ranked = rankBotsForTask(uiTask, [idleBackendBot, devopsBot]);
    expect(ranked[0].bot.id).toBe("bot-be");

    // Clear override restores heuristic backend domain
    clearBotDomainOverride(idleBackendBot.id);
    expect(loadBotDomainOverrides()[idleBackendBot.id]).toBeUndefined();
    expect(detectBotDomains(idleBackendBot)).toContain("backend");
  });
});
