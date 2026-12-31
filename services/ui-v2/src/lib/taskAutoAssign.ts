import type { BotBubble, BotTask } from "@/lib/companyTypes";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";

export type TechDomain =
  | "frontend"
  | "backend"
  | "database"
  | "devops"
  | "qa"
  | "security"
  | "fullstack";

export interface DomainMeta {
  id: TechDomain;
  label: string;
  keywords: string[];
  repoPatterns: string[];
}

export const DOMAIN_CATALOG: DomainMeta[] = [
  {
    id: "frontend",
    label: "Frontend / UI",
    keywords: [
      "frontend",
      "ui",
      "react",
      "tailwind",
      "css",
      "html",
      "component",
      "giao diện",
      "layout",
      "modal",
      "dialog",
      "navbar",
      "sidebar",
      "view",
      "screen",
      "form",
      "button",
      "design",
      "viewport",
      "canvas",
      "threejs",
      "widget",
      "style",
      "animation",
      "client",
      "spa",
      "tab",
    ],
    repoPatterns: ["ui", "frontend", "web", "client", "applet", "components"],
  },
  {
    id: "backend",
    label: "Backend / API",
    keywords: [
      "backend",
      "api",
      "server",
      "fastapi",
      "express",
      "python",
      "endpoint",
      "route",
      "router",
      "controller",
      "service",
      "middleware",
      "auth",
      "jwt",
      "oauth",
      "token",
      "session",
      "http",
      "rest",
      "json",
      "graphql",
      "rpc",
    ],
    repoPatterns: ["api", "backend", "server", "services/api"],
  },
  {
    id: "database",
    label: "Database / SQL",
    keywords: [
      "database",
      "db",
      "sql",
      "postgres",
      "postgresql",
      "firestore",
      "firebase",
      "drizzle",
      "prisma",
      "migration",
      "schema",
      "cơ sở dữ liệu",
      "bảng",
      "table",
      "entity",
      "query",
      "index",
      "relations",
      "rules",
    ],
    repoPatterns: ["db", "database", "postgres", "sql", "firestore"],
  },
  {
    id: "devops",
    label: "DevOps / Infra",
    keywords: [
      "devops",
      "docker",
      "infra",
      "infrastructure",
      "ci",
      "cd",
      "deploy",
      "k8s",
      "kubernetes",
      "pipeline",
      "nginx",
      "cloud",
      "gcp",
      "aws",
      "release",
      "github actions",
      "triển khai",
      "container",
      "build",
    ],
    repoPatterns: ["infra", "devops", "deploy", "docker", ".github"],
  },
  {
    id: "qa",
    label: "QA / Testing",
    keywords: [
      "qa",
      "test",
      "testing",
      "unit test",
      "vitest",
      "jest",
      "pytest",
      "coverage",
      "audit",
      "kiểm thử",
      "bug",
      "reproduce",
      "mock",
      "e2e",
      "assert",
      "benchmark",
    ],
    repoPatterns: ["test", "tests", "qa", "spec"],
  },
  {
    id: "security",
    label: "Security / Rules",
    keywords: [
      "security",
      "bảo mật",
      "audit",
      "permission",
      "rbac",
      "vulnerability",
      "xss",
      "csrf",
      "sanitize",
      "rules",
      "access",
    ],
    repoPatterns: ["security", "rules"],
  },
  {
    id: "fullstack",
    label: "Fullstack / General",
    keywords: ["fullstack", "general", "core", "agentos", "feature", "task", "tổng hợp"],
    repoPatterns: ["agentos", "core", "main"],
  },
];

export interface BotLoadProfile {
  botId: string;
  botName: string;
  activeCount: number;
  queuedCount: number;
  totalPending: number;
  status: string;
  loadScore: number; // 0 to 100, 100 = completely free
  loadLabel: string;
  isBlocked: boolean;
}

export interface BotAssignmentRecommendation {
  bot: BotBubble;
  compositeScore: number; // 0 to 100
  expertiseScore: number; // 0 to 100
  loadScore: number; // 0 to 100
  matchedDomains: string[];
  expertiseSummary: string;
  loadSummary: string;
  reason: string;
}

/**
 * Normalizes text for keyword matching.
 */
function normalizeText(text: string | null | undefined): string {
  return (text || "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}_\s/-]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * Extracts tech domains from text (e.g. task title + spec).
 */
export function detectDomainsFromText(text: string): TechDomain[] {
  const norm = normalizeText(text);
  if (!norm) return ["fullstack"];

  const matched: Array<{ domain: TechDomain; count: number }> = [];

  for (const meta of DOMAIN_CATALOG) {
    if (meta.id === "fullstack") continue;
    let hitCount = 0;
    for (const kw of meta.keywords) {
      const escaped = kw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const regex = new RegExp(`(^|\\s)${escaped}(\\s|$)`, "i");
      if (regex.test(norm)) {
        hitCount += 1;
      }
    }
    if (hitCount > 0) {
      matched.push({ domain: meta.id, count: hitCount });
    }
  }

  if (matched.length === 0) return ["fullstack"];
  matched.sort((a, b) => b.count - a.count);
  return matched.map((m) => m.domain);
}

/**
 * Detects technical domains of a bot based on name, repo, and kind.
 */
export function detectBotDomains(bot: BotBubble): TechDomain[] {
  const haystack = `${bot.name} ${bot.repo || ""} ${bot.id}`.toLowerCase();
  const matched = new Set<TechDomain>();

  for (const meta of DOMAIN_CATALOG) {
    if (meta.id === "fullstack") continue;
    for (const kw of meta.keywords) {
      if (haystack.includes(kw.toLowerCase())) {
        matched.add(meta.id);
        break;
      }
    }
    for (const rp of meta.repoPatterns) {
      if (haystack.includes(rp.toLowerCase())) {
        matched.add(meta.id);
        break;
      }
    }
  }

  if (matched.size === 0) {
    matched.add("fullstack");
  }
  return Array.from(matched);
}

/**
 * Computes the real-time load profile of a bot.
 */
export function calculateBotLoad(
  bot: BotBubble,
  companyTasks: BotTask[] = [],
  simulatedExtraLoad: number = 0,
): BotLoadProfile {
  let activeCount = 0;
  let queuedCount = 0;

  if (companyTasks && companyTasks.length > 0) {
    for (const t of companyTasks) {
      if (t.botId === bot.id) {
        const bucket = normalizeDeskTaskBucket(t.status);
        if (bucket === "active") activeCount += 1;
        if (bucket === "queued") queuedCount += 1;
      }
    }
  } else if (bot.taskCounts) {
    activeCount = bot.taskCounts.active || 0;
    queuedCount = bot.taskCounts.queued || 0;
  }

  const totalPending = activeCount + queuedCount + simulatedExtraLoad;
  const isBlocked = bot.status === "blocked";

  // Load Score calculation (100 = completely free, 0 = overloaded/blocked)
  let loadScore = 100;

  if (isBlocked) {
    loadScore = 15;
  } else {
    // Deduct for active tasks (25 pts each) and queued tasks (12 pts each)
    const taskPenalty = activeCount * 25 + (queuedCount + simulatedExtraLoad) * 12;
    loadScore = Math.max(10, 100 - taskPenalty);

    if (bot.status === "working" && activeCount === 0) {
      loadScore = Math.max(10, loadScore - 15);
    } else if (bot.status === "waiting") {
      loadScore = Math.max(10, loadScore - 10);
    }
  }

  let loadLabel = "Rảnh · 0 task";
  if (isBlocked) {
    loadLabel = "Bị chặn · Cần duyệt gate";
  } else if (totalPending === 0) {
    loadLabel = bot.status === "idle" || bot.status === "done" ? "Rảnh · Sẵn sàng" : "Rảnh · 0 task";
  } else if (totalPending === 1 && activeCount === 1) {
    loadLabel = "Tải nhẹ · 1 task đang chạy";
  } else if (totalPending === 1 && queuedCount >= 1) {
    loadLabel = "Tải nhẹ · 1 task chờ";
  } else if (totalPending <= 3) {
    loadLabel = `Đang chạy ${activeCount} task · ${queuedCount + simulatedExtraLoad} chờ`;
  } else {
    loadLabel = `Bận cao · ${totalPending} task`;
  }

  return {
    botId: bot.id,
    botName: bot.name,
    activeCount,
    queuedCount: queuedCount + simulatedExtraLoad,
    totalPending,
    status: bot.status,
    loadScore: Math.round(loadScore),
    loadLabel,
    isBlocked,
  };
}

/**
 * Computes how well a bot matches the technical requirements of a task.
 */
export function calculateExpertiseMatch(
  task: Pick<BotTask, "title" | "spec">,
  bot: BotBubble,
): { score: number; matchedDomains: TechDomain[]; summary: string } {
  const taskText = `${task.title} ${task.spec || ""}`.trim();
  const taskDomains = detectDomainsFromText(taskText);
  const botDomains = detectBotDomains(bot);

  const matchedDomains = taskDomains.filter((d) => botDomains.includes(d));

  let score = 40; // Base baseline score for any bot

  if (taskDomains.includes("fullstack") || botDomains.includes("fullstack")) {
    score = 65;
  }

  if (matchedDomains.length > 0) {
    // Direct domain match
    score = Math.min(100, 75 + matchedDomains.length * 15);
  }

  // Bonus for matching repo context in bot or task
  if (bot.repo && taskText.toLowerCase().includes(bot.repo.toLowerCase())) {
    score = Math.min(100, score + 15);
  }

  // Terminal vs Chat alignment:
  // DevOps/docker/shell tasks score slightly higher with terminal bots
  const isCliTask = /docker|deploy|bash|curl|script|terminal|ci|cd/i.test(taskText);
  if (isCliTask && bot.kind === "terminal") {
    score = Math.min(100, score + 10);
  } else if (!isCliTask && bot.kind === "chat") {
    score = Math.min(100, score + 5);
  }

  const domainLabels = (matchedDomains.length > 0 ? matchedDomains : botDomains)
    .map((d) => DOMAIN_CATALOG.find((m) => m.id === d)?.label ?? d)
    .join(" · ");

  return {
    score: Math.round(score),
    matchedDomains,
    summary: domainLabels || "Kỹ thuật tổng hợp",
  };
}

/**
 * Evaluates all candidate bots for a task and ranks them based on
 * technical expertise and current load.
 */
export function rankBotsForTask(
  task: Pick<BotTask, "title"> & Partial<Pick<BotTask, "taskId" | "spec" | "botId">>,
  bots: BotBubble[],
  companyTasks: BotTask[] = [],
  simulatedLoads: Record<string, number> = {},
): BotAssignmentRecommendation[] {
  if (!bots || bots.length === 0) return [];

  const results: BotAssignmentRecommendation[] = bots.map((bot) => {
    const extraLoad = simulatedLoads[bot.id] ?? 0;
    const load = calculateBotLoad(bot, companyTasks, extraLoad);
    const exp = calculateExpertiseMatch({ title: task.title, spec: task.spec ?? "" }, bot);

    // Composite formula: 60% Technical Expertise + 40% Current Load Availability
    let composite = exp.score * 0.6 + load.loadScore * 0.4;

    if (load.isBlocked) {
      composite = Math.min(composite, 25);
    }

    const compositeScore = Math.round(composite);

    let reason = "";
    if (load.isBlocked) {
      reason = "Bot đang bị chặn gate, ưu tiên xử lý gate trước.";
    } else if (exp.matchedDomains.length > 0 && load.totalPending === 0) {
      reason = `Chuyên môn khớp (${exp.summary}) và đang rảnh.`;
    } else if (exp.matchedDomains.length > 0) {
      reason = `Chuyên môn khớp (${exp.summary}), tải hiện tại: ${load.totalPending} task.`;
    } else if (load.totalPending === 0) {
      reason = `Đang rảnh sẵn sàng nhận việc (${exp.summary}).`;
    } else {
      reason = `Tải ${load.totalPending} task · ${exp.summary}.`;
    }

    return {
      bot,
      compositeScore,
      expertiseScore: exp.score,
      loadScore: load.loadScore,
      matchedDomains: exp.matchedDomains,
      expertiseSummary: exp.summary,
      loadSummary: load.loadLabel,
      reason,
    };
  });

  // Sort descending by compositeScore; tie-break with fewer tasks and idle status
  results.sort((a, b) => {
    if (b.compositeScore !== a.compositeScore) {
      return b.compositeScore - a.compositeScore;
    }
    if (b.loadScore !== a.loadScore) {
      return b.loadScore - a.loadScore;
    }
    return a.bot.name.localeCompare(b.bot.name);
  });

  return results;
}

/**
 * Picks the single best bot to assign for a task.
 */
export function pickBestBotForTask(
  task: Pick<BotTask, "title"> & Partial<Pick<BotTask, "taskId" | "spec" | "botId">>,
  bots: BotBubble[],
  companyTasks: BotTask[] = [],
  simulatedLoads: Record<string, number> = {},
): BotAssignmentRecommendation | null {
  const ranked = rankBotsForTask(task, bots, companyTasks, simulatedLoads);
  return ranked[0] ?? null;
}

export interface BatchAssignmentPlanItem {
  task: BotTask;
  recommendation: BotAssignmentRecommendation;
}

/**
 * Calculates a balanced batch assignment plan for multiple tasks across available bots.
 * As tasks are assigned, projected load is simulated so tasks distribute fairly.
 */
export function planBatchAutoAssignment(
  tasks: BotTask[],
  bots: BotBubble[],
  companyTasks: BotTask[] = [],
): BatchAssignmentPlanItem[] {
  const plan: BatchAssignmentPlanItem[] = [];
  const simulatedLoads: Record<string, number> = {};

  for (const task of tasks) {
    const best = pickBestBotForTask(task, bots, companyTasks, simulatedLoads);
    if (!best) continue;

    plan.push({
      task,
      recommendation: best,
    });

    simulatedLoads[best.bot.id] = (simulatedLoads[best.bot.id] ?? 0) + 1;
  }

  return plan;
}
