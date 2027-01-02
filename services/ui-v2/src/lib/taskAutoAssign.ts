import type { BotBubble, BotTask } from "@/lib/companyTypes";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";
import { defineMessages, t } from "@/lib/i18n";

const assignMsgs = defineMessages({
  loadIdle: { id: "shell.assign.load-idle", defaultMessage: "Rảnh · 0 task", description: "Idle bot load label" },
  loadBlocked: { id: "shell.assign.load-blocked", defaultMessage: "Bị chặn · Cần duyệt gate", description: "Blocked bot load label" },
  loadDraining: { id: "shell.assign.load-draining", defaultMessage: "Tạm nghỉ (Draining)", description: "Draining bot load label" },
  loadReady: { id: "shell.assign.load-ready", defaultMessage: "Rảnh · Sẵn sàng", description: "Idle and ready bot load label" },
  loadLightActive: { id: "shell.assign.load-light-active", defaultMessage: "Tải nhẹ · 1 task đang chạy", description: "Light load active label" },
  loadLightQueued: { id: "shell.assign.load-light-queued", defaultMessage: "Tải nhẹ · 1 task chờ", description: "Light load queued label" },
  loadMedium: { id: "shell.assign.load-medium", defaultMessage: "Đang chạy {active} task · {queued} chờ", description: "Medium load label" },
  loadBusy: { id: "shell.assign.load-busy", defaultMessage: "Bận cao · {total} task", description: "High load label" },
  expGeneral: { id: "shell.assign.exp-general", defaultMessage: "Kỹ thuật tổng hợp", description: "Fallback expertise summary" },
  reasonBlocked: { id: "shell.assign.reason-blocked", defaultMessage: "Bot đang bị chặn gate, ưu tiên xử lý gate trước.", description: "Recommendation reason when bot is blocked" },
  reasonDraining: { id: "shell.assign.reason-draining", defaultMessage: "Bot đang ở chế độ tạm nghỉ (draining), không ưu tiên giao task mới.", description: "Recommendation reason when bot is draining" },
  reasonMatchFree: { id: "shell.assign.reason-match-free", defaultMessage: "Chuyên môn khớp ({summary}) và đang rảnh.", description: "Recommendation reason when expertise matches and bot is free" },
  reasonMatchLoad: { id: "shell.assign.reason-match-load", defaultMessage: "Chuyên môn khớp ({summary}), tải hiện tại: {total} task.", description: "Recommendation reason when expertise matches with load" },
  reasonFree: { id: "shell.assign.reason-free", defaultMessage: "Đang rảnh sẵn sàng nhận việc ({summary}).", description: "Recommendation reason when bot is free" },
  reasonLoad: { id: "shell.assign.reason-load", defaultMessage: "Tải {total} task · {summary}.", description: "Fallback recommendation reason with load" },
});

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
      "giao diện", // i18n-ignore: keyword matching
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
      "cơ sở dữ liệu", // i18n-ignore: keyword matching
      "bảng", // i18n-ignore: keyword matching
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
      "triển khai", // i18n-ignore: keyword matching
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
      "kiểm thử", // i18n-ignore: keyword matching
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
      "bảo mật", // i18n-ignore: keyword matching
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
    keywords: ["fullstack", "general", "core", "agentos", "feature", "task", "tổng hợp"], // i18n-ignore: keyword matching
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

export const BOT_DOMAIN_OVERRIDES_KEY = "agentos.bot_domain_overrides.v1";
export const BOT_DOMAINS_EVENT = "agentos:bot-domains-changed";

const VALID_DOMAINS = new Set<TechDomain>(DOMAIN_CATALOG.map((m) => m.id));

export function sanitizeBotDomainOverrides(raw: unknown): Record<string, TechDomain[]> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  const out: Record<string, TechDomain[]> = {};
  for (const [rawBotId, value] of Object.entries(raw as Record<string, unknown>)) {
    if (Object.keys(out).length >= 50) break;
    const botId = typeof rawBotId === "string" ? rawBotId.trim().slice(0, 64) : "";
    if (!botId || !Array.isArray(value)) continue;
    const clean = Array.from(
      new Set(value.filter((d): d is TechDomain => typeof d === "string" && VALID_DOMAINS.has(d as TechDomain))),
    ).slice(0, 7);
    if (clean.length > 0) out[botId] = clean;
  }
  return out;
}

export function loadBotDomainOverrides(): Record<string, TechDomain[]> {
  try {
    if (typeof window === "undefined" || !window.localStorage) return {};
    const raw = window.localStorage.getItem(BOT_DOMAIN_OVERRIDES_KEY);
    if (!raw) return {};
    return sanitizeBotDomainOverrides(JSON.parse(raw) as unknown);
  } catch {
    return {};
  }
}

export function saveBotDomainOverrides(overrides: Record<string, TechDomain[]>): void {
  try {
    if (typeof window === "undefined" || !window.localStorage) return;
    const clean = sanitizeBotDomainOverrides(overrides);
    window.localStorage.setItem(BOT_DOMAIN_OVERRIDES_KEY, JSON.stringify(clean));
    window.dispatchEvent(new CustomEvent(BOT_DOMAINS_EVENT, { detail: clean }));
  } catch {
    /* ignore storage quota */
  }
}

export function toggleBotDomainOverride(
  bot: BotBubble,
  domain: TechDomain,
): Record<string, TechDomain[]> {
  const current = loadBotDomainOverrides();
  const base = current[bot.id] ?? detectBotDomains(bot, {});
  const has = base.includes(domain);
  const nextDomains = has ? base.filter((d) => d !== domain) : [...base, domain];
  const next: Record<string, TechDomain[]> = { ...current };
  if (nextDomains.length > 0) {
    next[bot.id] = nextDomains;
  } else {
    delete next[bot.id];
  }
  saveBotDomainOverrides(next);
  return next;
}

export function clearBotDomainOverride(botId: string): Record<string, TechDomain[]> {
  const current = loadBotDomainOverrides();
  if (!(botId in current)) return current;
  const next = { ...current };
  delete next[botId];
  saveBotDomainOverrides(next);
  return next;
}

/**
 * Detects technical domains of a bot based on manual overrides (if set),
 * otherwise falls back to heuristics from name, repo, and id.
 */
export function detectBotDomains(
  bot: BotBubble,
  overrides: Record<string, TechDomain[]> = loadBotDomainOverrides(),
): TechDomain[] {
  const manual = overrides[bot.id];
  if (manual && manual.length > 0) {
    return manual.filter((d) => VALID_DOMAINS.has(d));
  }
  if (Array.isArray(bot.domains) && bot.domains.length > 0) {
    const regDomains = bot.domains.filter((d): d is TechDomain => VALID_DOMAINS.has(d as TechDomain));
    if (regDomains.length > 0) return regDomains;
  }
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
  const isDraining = Boolean(bot.draining);
  const maxConc = Math.max(1, bot.maxConcurrency ?? 2);

  // Load Score calculation (100 = completely free, 0 = overloaded/blocked/draining)
  let loadScore = 100;

  if (isBlocked) {
    loadScore = 15;
  } else if (isDraining) {
    loadScore = 10;
  } else {
    const activePenaltyPerTask = Math.round(50 / maxConc);
    const taskPenalty = activeCount * activePenaltyPerTask + (queuedCount + simulatedExtraLoad) * 12;
    loadScore = Math.max(10, 100 - taskPenalty);

    if (bot.status === "working" && activeCount === 0) {
      loadScore = Math.max(10, loadScore - 15);
    } else if (bot.status === "waiting") {
      loadScore = Math.max(10, loadScore - 10);
    }
  }

  let loadLabel = t(assignMsgs.loadIdle);
  if (isBlocked) {
    loadLabel = t(assignMsgs.loadBlocked);
  } else if (isDraining) {
    loadLabel = t(assignMsgs.loadDraining);
  } else if (totalPending === 0) {
    loadLabel = bot.status === "idle" || bot.status === "done" ? t(assignMsgs.loadReady) : t(assignMsgs.loadIdle);
  } else if (totalPending === 1 && activeCount === 1) {
    loadLabel = t(assignMsgs.loadLightActive);
  } else if (totalPending === 1 && queuedCount >= 1) {
    loadLabel = t(assignMsgs.loadLightQueued);
  } else if (totalPending <= 3) {
    loadLabel = t(assignMsgs.loadMedium, { active: activeCount, queued: queuedCount + simulatedExtraLoad });
  } else {
    loadLabel = t(assignMsgs.loadBusy, { total: totalPending });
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
    summary: domainLabels || t(assignMsgs.expGeneral),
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

    const lowerText = `${task.title} ${task.spec ?? ""}`.toLowerCase();
    if (bot.role === "reviewer" && /review|audit|gate|security|peer/i.test(lowerText)) {
      composite = Math.min(100, composite + 8);
    } else if (bot.role === "qa" && /test|qa|vitest|pytest|bug|reproduce/i.test(lowerText)) {
      composite = Math.min(100, composite + 8);
    } else if (bot.role === "architect" && /plan|architect|design|spec|schema/i.test(lowerText)) {
      composite = Math.min(100, composite + 8);
    }

    if (load.isBlocked) {
      composite = Math.min(composite, 25);
    }
    if (bot.draining) {
      composite = Math.min(composite, 20);
    }

    const compositeScore = Math.round(composite);

    let reason = "";
    if (load.isBlocked) {
      reason = t(assignMsgs.reasonBlocked);
    } else if (bot.draining) {
      reason = t(assignMsgs.reasonDraining);
    } else if (exp.matchedDomains.length > 0 && load.totalPending === 0) {
      reason = t(assignMsgs.reasonMatchFree, { summary: exp.summary });
    } else if (exp.matchedDomains.length > 0) {
      reason = t(assignMsgs.reasonMatchLoad, { summary: exp.summary, total: load.totalPending });
    } else if (load.totalPending === 0) {
      reason = t(assignMsgs.reasonFree, { summary: exp.summary });
    } else {
      reason = t(assignMsgs.reasonLoad, { total: load.totalPending, summary: exp.summary });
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

export function pickIndependentReviewerBot(
  bots: BotBubble[],
  authorBotId?: string | null,
): BotBubble | null {
  const candidates = bots.filter(
    (b) => b.kind !== "terminal" && !b.draining && b.status !== "blocked" && (!authorBotId || b.id !== authorBotId),
  );
  const roleReviewer = candidates.find((b) => b.role === "reviewer");
  if (roleReviewer) return roleReviewer;
  const qaOrArchitect = candidates.find((b) => b.role === "qa" || b.role === "architect");
  return qaOrArchitect ?? candidates[0] ?? null;
}
