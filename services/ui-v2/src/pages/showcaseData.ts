import { t } from "@/lib/i18n";
import { showcaseMsgs } from "./showcaseMessages";

export type ShowcaseView = "home" | "work";
export type ShowcasePanelTab = "chat" | "context" | "diff";
export type ShowcaseSnippetGroup = "all" | "test" | "git" | "db" | "deploy";

export interface ShowcaseGate {
  id: string;
  question: string;
  botName: string;
  repo: string;
  status: "pending" | "approved" | "rejected";
}

export interface ShowcaseTask {
  id: string;
  title: string;
  repo: string;
  bucket: "failed" | "active" | "queued" | "done";
  panelId?: string;
}

export interface ShowcaseChatMsg {
  id: string;
  sender: "worker" | "dev";
  author: string;
  time: string;
  text: string;
}

export interface ShowcaseChecklistItem {
  id: string;
  text: string;
  done: boolean;
}

export interface ShowcaseDiffLine {
  type: "ctx" | "add" | "del";
  oldNo?: number;
  newNo?: number;
  text: string;
}

export interface ShowcaseLogLine {
  time: string;
  level: "pass" | "fail" | "info";
  text: string;
}

export interface ShowcasePanel {
  id: string;
  code: string;
  title: string;
  botName: string;
  taskType: "feat" | "bug";
  status: "active" | "blocked" | "done";
  repo: string;
  branch: string;
  prUrl: string;
  prLabel: string;
  activeTab: ShowcasePanelTab;
  messages: ShowcaseChatMsg[];
  checklist: ShowcaseChecklistItem[];
  scratchpad: string;
  diffFile: string;
  diffLines: ShowcaseDiffLine[];
  logs: ShowcaseLogLine[];
}

export interface ShowcaseSnippet {
  id: string;
  group: Exclude<ShowcaseSnippetGroup, "all">;
  label: string;
  command: string;
}

export interface ShowcaseCommit {
  sha: string;
  time: string;
  message: string;
  repo: string;
}

export interface ShowcaseTodo {
  id: string;
  text: string;
  done: boolean;
}

export interface ShowcaseChapter {
  index: number;
  time: string;
  title: string;
  description: string;
  view: ShowcaseView;
  focusPanelId: string | null;
  panelTabs: Record<string, ShowcasePanelTab>;
}

export interface ShowcaseState {
  gates: ShowcaseGate[];
  tasks: ShowcaseTask[];
  panels: ShowcasePanel[];
  todos: ShowcaseTodo[];
  standupNote: string;
  resolvedCount: number;
}

export const SHOWCASE_DEV_NAME = "Minh Nguyen";
export const SHOWCASE_WORKSPACE_TITLE = "AgentOS";

export function getShowcaseChapters(): ShowcaseChapter[] {
  return [
    {
      index: 0,
      time: "08:45",
      title: t(showcaseMsgs.ch1Title),
      description: t(showcaseMsgs.ch1Action),
      view: "home",
      focusPanelId: null,
      panelTabs: { "pay-412": "chat", "auth-189": "chat" },
    },
    {
      index: 1,
      time: "09:05",
      title: t(showcaseMsgs.ch2Title),
      description: t(showcaseMsgs.ch2Action),
      view: "home",
      focusPanelId: null,
      panelTabs: { "pay-412": "chat", "auth-189": "chat" },
    },
    {
      index: 2,
      time: "10:15",
      title: t(showcaseMsgs.ch3Title),
      description: t(showcaseMsgs.ch3Action),
      view: "work",
      focusPanelId: null,
      panelTabs: { "pay-412": "chat", "auth-189": "chat" },
    },
    {
      index: 3,
      time: "11:30",
      title: t(showcaseMsgs.ch4Title),
      description: t(showcaseMsgs.ch4Action),
      view: "work",
      focusPanelId: null,
      panelTabs: { "pay-412": "context", "auth-189": "chat" },
    },
    {
      index: 4,
      time: "14:00",
      title: t(showcaseMsgs.ch5Title),
      description: t(showcaseMsgs.ch5Action),
      view: "work",
      focusPanelId: null,
      panelTabs: { "pay-412": "diff", "auth-189": "chat" },
    },
    {
      index: 5,
      time: "15:10",
      title: t(showcaseMsgs.ch6Title),
      description: t(showcaseMsgs.ch6Action),
      view: "work",
      focusPanelId: "auth-189",
      panelTabs: { "pay-412": "diff", "auth-189": "chat" },
    },
    {
      index: 6,
      time: "17:15",
      title: t(showcaseMsgs.ch7Title),
      description: t(showcaseMsgs.ch7Action),
      view: "home",
      focusPanelId: null,
      panelTabs: { "pay-412": "diff", "auth-189": "context" },
    },
  ];
}

export const SHOWCASE_SNIPPETS: ShowcaseSnippet[] = [
  {
    id: "sn-test-webhook",
    group: "test",
    label: "Webhook retry tests",
    command: "pnpm --filter checkout-service test:webhook",
  },
  {
    id: "sn-test-auth",
    group: "test",
    label: "Concurrent refresh test",
    command: "pnpm --filter auth-service vitest run refresh.race.test.ts",
  },
  {
    id: "sn-git-sync",
    group: "git",
    label: "Rebase feature branch",
    command: "git fetch origin && git rebase origin/main",
  },
  {
    id: "sn-db-migrate",
    group: "db",
    label: "Run pending migrations",
    command: "pnpm --filter checkout-service db:migrate:status",
  },
  {
    id: "sn-deploy-staging",
    group: "deploy",
    label: "Tail staging webhook logs",
    command: "kubectl logs -n staging -l app=checkout-webhook --tail=80",
  },
];

export const SHOWCASE_COMMITS: ShowcaseCommit[] = [
  {
    sha: "a4f91c2",
    time: "14:42",
    message: "feat(webhook): add jittered exponential backoff & Idempotency-Key",
    repo: "checkout-service",
  },
  {
    sha: "7d3e08b",
    time: "15:36",
    message: "fix(auth): guard refresh token rotation with 3s lock and grace window",
    repo: "auth-service",
  },
  {
    sha: "19c204a",
    time: "16:18",
    message: "test(webhook): assert 4xx non-retry and 429 backoff ordering",
    repo: "checkout-service",
  },
];

export function buildShowcaseStateForChapter(chapterIndex: number): ShowcaseState {
  const afterTriage = chapterIndex >= 1;
  const afterContext = chapterIndex >= 3;
  const afterDiff = chapterIndex >= 4;
  const afterFocus = chapterIndex >= 5;
  const atWrapUp = chapterIndex >= 6;

  return {
    gates: [
      {
        id: "gate-mig-412",
        question: t(showcaseMsgs.gate1Question),
        botName: "checkout-bot",
        repo: "acme/checkout-service",
        status: afterTriage ? "approved" : "pending",
      },
    ],
    tasks: [
      {
        id: "task-failed-wh",
        title: t(showcaseMsgs.taskFailedTitle),
        repo: "acme/checkout-service",
        bucket: atWrapUp ? "done" : afterTriage ? "active" : "failed",
        panelId: "pay-412",
      },
      {
        id: "task-pay-412",
        title: t(showcaseMsgs.taskPayTitle),
        repo: "acme/checkout-service",
        bucket: afterDiff ? "done" : "active",
        panelId: "pay-412",
      },
      {
        id: "task-auth-189",
        title: t(showcaseMsgs.taskAuthTitle),
        repo: "acme/auth-service",
        bucket: atWrapUp ? "done" : "active",
        panelId: "auth-189",
      },
      {
        id: "task-q1",
        title: t(showcaseMsgs.taskQueued1),
        repo: "acme/checkout-service",
        bucket: "queued",
      },
      {
        id: "task-q2",
        title: t(showcaseMsgs.taskQueued2),
        repo: "acme/docs",
        bucket: "queued",
      },
      {
        id: "task-q3",
        title: t(showcaseMsgs.taskQueued3),
        repo: "acme/checkout-service",
        bucket: "queued",
      },
    ],
    panels: [
      {
        id: "pay-412",
        code: "PAY-412",
        title: t(showcaseMsgs.taskPayTitle),
        botName: "checkout-bot",
        taskType: "feat",
        status: afterDiff ? "done" : "active",
        repo: "acme/checkout-service",
        branch: "feat/pay-412-webhook-backoff",
        prUrl: "https://github.com/acme/checkout-service/pull/412",
        prLabel: "PR #412",
        activeTab: afterDiff ? "diff" : afterContext ? "context" : "chat",
        messages: [
          { id: "p1", sender: "worker", author: "checkout-bot", time: "10:16", text: t(showcaseMsgs.payMsg1) },
          { id: "p2", sender: "dev", author: SHOWCASE_DEV_NAME, time: "10:21", text: t(showcaseMsgs.payMsg2) },
          { id: "p3", sender: "worker", author: "checkout-bot", time: "10:34", text: t(showcaseMsgs.payMsg3) },
        ],
        checklist: [
          { id: "pc1", text: t(showcaseMsgs.payChk1), done: true },
          { id: "pc2", text: t(showcaseMsgs.payChk2), done: afterContext },
          { id: "pc3", text: t(showcaseMsgs.payChk3), done: afterDiff },
        ],
        scratchpad: t(showcaseMsgs.payScratch),
        diffFile: "src/webhooks/dispatcher.ts",
        diffLines: [
          { type: "ctx", oldNo: 41, newNo: 41, text: "export async function dispatchWebhook(delivery: Delivery) {" },
          { type: "del", oldNo: 42, text: "  return fetch(delivery.endpoint, { method: 'POST', body: delivery.payload });" },
          { type: "add", newNo: 42, text: "  const maxAttempts = 5;" },
          { type: "add", newNo: 43, text: "  for (let attempt = 1; attempt <= maxAttempts; attempt++) {" },
          { type: "add", newNo: 44, text: "    const res = await fetch(delivery.endpoint, {" },
          { type: "add", newNo: 45, text: "      method: 'POST'," },
          { type: "add", newNo: 46, text: "      headers: { 'Idempotency-Key': delivery.id }," },
          { type: "add", newNo: 47, text: "      signal: AbortSignal.timeout(4000)," },
          { type: "add", newNo: 48, text: "      body: delivery.payload," },
          { type: "add", newNo: 49, text: "    });" },
          { type: "add", newNo: 50, text: "    if (res.ok || (res.status < 500 && res.status !== 429)) return res;" },
          { type: "add", newNo: 51, text: "    await sleep(Math.min(8000, 250 * 2 ** attempt) + randomJitter(150));" },
          { type: "add", newNo: 52, text: "  }" },
          { type: "ctx", oldNo: 43, newNo: 53, text: "}" },
        ],
        logs: afterTriage
          ? [
              { time: "14:01:02", level: "info", text: "RUN  src/webhooks/dispatcher.test.ts" },
              { time: "14:01:04", level: "pass", text: "skips retries for HTTP 400 and 404 responses (18ms)" },
              { time: "14:01:05", level: "pass", text: "retries HTTP 429 and 502 with jittered backoff (642ms)" },
              { time: "14:01:05", level: "pass", text: "preserves Idempotency-Key across all attempts (22ms)" },
            ]
          : [
              { time: "08:39:11", level: "info", text: "RUN  src/webhooks/dispatcher.test.ts" },
              { time: "08:39:15", level: "fail", text: "FAIL retries HTTP 502 with jittered backoff — timeout after 4000ms" },
              { time: "08:39:15", level: "info", text: "Expected Idempotency-Key header on retry attempt 2" },
            ],
      },
      {
        id: "auth-189",
        code: "AUTH-189",
        title: t(showcaseMsgs.taskAuthTitle),
        botName: "auth-bot",
        taskType: "bug",
        status: atWrapUp ? "done" : afterFocus ? "active" : "blocked",
        repo: "acme/auth-service",
        branch: "fix/auth-189-refresh-mutex",
        prUrl: "https://github.com/acme/auth-service/pull/189",
        prLabel: "PR #189",
        activeTab: "chat",
        messages: [
          { id: "a1", sender: "worker", author: "auth-bot", time: "10:19", text: t(showcaseMsgs.authMsg1) },
          { id: "a2", sender: "dev", author: SHOWCASE_DEV_NAME, time: "15:11", text: t(showcaseMsgs.authMsg2) },
          { id: "a3", sender: "worker", author: "auth-bot", time: "15:24", text: t(showcaseMsgs.authMsg3) },
        ],
        checklist: [
          { id: "ac1", text: t(showcaseMsgs.authChk1), done: true },
          { id: "ac2", text: t(showcaseMsgs.authChk2), done: afterFocus },
          { id: "ac3", text: t(showcaseMsgs.authChk3), done: atWrapUp },
        ],
        scratchpad: t(showcaseMsgs.authScratch),
        diffFile: "src/auth/refreshMutex.ts",
        diffLines: [
          { type: "ctx", oldNo: 12, newNo: 12, text: "export async function rotateRefreshToken(userId: string, token: string) {" },
          { type: "add", newNo: 13, text: "  return withRedisLock(`refresh:${userId}`, 3000, async () => {" },
          { type: "add", newNo: 14, text: "    const cached = await getGraceToken(userId, token);" },
          { type: "add", newNo: 15, text: "    if (cached) return cached;" },
          { type: "ctx", oldNo: 13, newNo: 16, text: "    const next = await issueTokenPair(userId);" },
          { type: "add", newNo: 17, text: "    await setGraceToken(userId, token, next, 5);" },
          { type: "ctx", oldNo: 14, newNo: 18, text: "    return next;" },
          { type: "add", newNo: 19, text: "  });" },
          { type: "ctx", oldNo: 15, newNo: 20, text: "}" },
        ],
        logs: [
          { time: "15:23:44", level: "info", text: "RUN  src/auth/refresh.race.test.ts" },
          { time: "15:23:46", level: "pass", text: "50 concurrent refresh requests yield 0 dropped sessions (418ms)" },
        ],
      },
    ],
    todos: [
      { id: "td1", text: t(showcaseMsgs.todo1), done: afterTriage },
      { id: "td2", text: t(showcaseMsgs.todo2), done: afterDiff },
      { id: "td3", text: t(showcaseMsgs.todo3), done: atWrapUp },
    ],
    standupNote: t(showcaseMsgs.standupDefaultNote),
    resolvedCount: afterTriage ? 2 : 0,
  };
}
