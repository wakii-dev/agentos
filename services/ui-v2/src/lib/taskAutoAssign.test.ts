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
  pickIndependentReviewerBot,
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

  it("prioritizes explicit blueprint bot.domains, penalizes draining bots, and scales load by maxConcurrency", () => {
    window.localStorage.removeItem(BOT_DOMAIN_OVERRIDES_KEY);

    const blueprintBot: BotBubble = {
      id: "bot-sec",
      name: "Helper Alpha",
      kind: "chat",
      repo: "agentos",
      status: "idle",
      role: "reviewer",
      domains: ["security", "backend"],
      maxConcurrency: 4,
    };

    expect(detectBotDomains(blueprintBot, {})).toEqual(["security", "backend"]);

    const activeTasks: BotTask[] = [
      { taskId: "t-c1", title: "A", spec: "A", status: "active", deps: [], result: null, runId: null, botId: "bot-sec" },
      { taskId: "t-c2", title: "B", spec: "B", status: "active", deps: [], result: null, runId: null, botId: "bot-be" },
    ];
    const highConcLoad = calculateBotLoad(blueprintBot, activeTasks);
    const defaultConcLoad = calculateBotLoad({ ...backendBot, maxConcurrency: 1 }, activeTasks);
    expect(highConcLoad.loadScore).toBeGreaterThan(defaultConcLoad.loadScore);

    const drainingBot: BotBubble = { ...frontendBot, draining: true };
    const drainingLoad = calculateBotLoad(drainingBot, []);
    expect(drainingLoad.loadScore).toBe(10);
    expect(drainingLoad.loadLabel).toContain("Draining");

    const uiTask: BotTask = {
      taskId: "t-drain-ui",
      title: "Fix React modal",
      spec: "Tailwind UI fix",
      status: "queued",
      deps: [],
      result: null,
      runId: null,
    };
    const ranked = rankBotsForTask(uiTask, [drainingBot, backendBot]);
    expect(ranked[0].bot.id).toBe("bot-be");
    const drainingEntry = ranked.find((r) => r.bot.id === drainingBot.id);
    expect(drainingEntry?.compositeScore).toBeLessThanOrEqual(20);
    expect(drainingEntry?.reason.toLowerCase()).toContain("draining");
  });

  it("picks an independent reviewer bot avoiding author, draining, blocked, and terminal bots", () => {
    const authorReviewer: BotBubble = {
      id: "bot-rev-author",
      name: "Author Reviewer",
      kind: "chat",
      repo: "agentos",
      status: "idle",
      role: "reviewer",
    };
    const drainingReviewer: BotBubble = {
      id: "bot-rev-drain",
      name: "Draining Reviewer",
      kind: "chat",
      repo: "agentos",
      status: "idle",
      role: "reviewer",
      draining: true,
    };
    const terminalQa: BotBubble = {
      id: "bot-qa-term",
      name: "Terminal QA",
      kind: "terminal",
      repo: "agentos",
      status: "idle",
      role: "qa",
    };
    const activeReviewer: BotBubble = {
      id: "bot-rev-active",
      name: "Independent Reviewer",
      kind: "chat",
      repo: "agentos",
      status: "idle",
      role: "reviewer",
    };
    const qaBot: BotBubble = {
      id: "bot-qa",
      name: "QA Auditor",
      kind: "chat",
      repo: "agentos",
      status: "idle",
      role: "qa",
    };

    const chosen = pickIndependentReviewerBot(
      [authorReviewer, drainingReviewer, terminalQa, qaBot, activeReviewer],
      "bot-rev-author",
    );
    expect(chosen?.id).toBe("bot-rev-active");

    const fallbackQa = pickIndependentReviewerBot(
      [authorReviewer, drainingReviewer, terminalQa, qaBot],
      "bot-rev-author",
    );
    expect(fallbackQa?.id).toBe("bot-qa");

    expect(pickIndependentReviewerBot([authorReviewer, drainingReviewer, terminalQa], "bot-rev-author")).toBeNull();
  });
});
