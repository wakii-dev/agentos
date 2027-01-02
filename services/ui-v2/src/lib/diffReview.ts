import { defineMessages, t } from "@/lib/i18n";

export type DiffCommentKind = "fix" | "question" | "suggestion";
export type DiffCommentSide = "old" | "new";
export type DiffCommentStatus = "draft" | "sent";

export interface DiffReviewComment {
  id: string;
  panelId: string;
  sourceRef: string;
  filePath: string;
  side: DiffCommentSide;
  lineNo: number | null;
  codeLine: string;
  kind: DiffCommentKind;
  body: string;
  status: DiffCommentStatus;
  createdAt: number;
}

export const MAX_DIFF_COMMENTS_PER_USER = 150;

const diffReviewMsgs = defineMessages({
  kindFix: { id: "shell.deskos.diff.prompt-kind-fix", defaultMessage: "Cần sửa", description: "Diff prompt kind label: fix" },
  kindQuestion: { id: "shell.deskos.diff.prompt-kind-question", defaultMessage: "Hỏi lại", description: "Diff prompt kind label: question" },
  kindSuggestion: { id: "shell.deskos.diff.prompt-kind-suggestion", defaultMessage: "Gợi ý tối ưu", description: "Diff prompt kind label: suggestion" },
  promptHeader: { id: "shell.deskos.diff.prompt-header", defaultMessage: "Vui lòng xem và xử lý {n} nhận xét review diff sau:", description: "Header sentence for batched diff review prompt" },
  promptFile: { id: "shell.deskos.diff.prompt-file", defaultMessage: "File: `{path}`", description: "File heading in batched diff review prompt" },
  promptSideOld: { id: "shell.deskos.diff.prompt-side-old", defaultMessage: "cũ", description: "Old diff side label" },
  promptSideNew: { id: "shell.deskos.diff.prompt-side-new", defaultMessage: "mới", description: "New diff side label" },
  promptLineLoc: { id: "shell.deskos.diff.prompt-line-loc", defaultMessage: "dòng {line} ({side})", description: "Line number and side label in prompt" },
  promptSideLocOld: { id: "shell.deskos.diff.prompt-side-loc-old", defaultMessage: "dòng cũ", description: "Fallback old line location label" },
  promptSideLocNew: { id: "shell.deskos.diff.prompt-side-loc-new", defaultMessage: "dòng mới", description: "Fallback new line location label" },
  promptFooter: { id: "shell.deskos.diff.prompt-footer", defaultMessage: "Sau khi sửa xong, hãy tóm tắt ngắn gọn thay đổi và kết quả kiểm tra/test.", description: "Footer instruction for batched diff review prompt" },
});

function getKindLabel(kind: DiffCommentKind): string {
  if (kind === "question") return t(diffReviewMsgs.kindQuestion);
  if (kind === "suggestion") return t(diffReviewMsgs.kindSuggestion);
  return t(diffReviewMsgs.kindFix);
}

export function sanitizeSafeHttpUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return null;
    return parsed.toString();
  } catch {
    return null;
  }
}

export function diffCommentsStorageKey(userKey?: string | null): string {
  const normalized = (userKey || "anon").trim().toLowerCase() || "anon";
  return `agentos.diff_review_comments.v1.${normalized}`;
}

export function loadDiffComments(userKey?: string | null): DiffReviewComment[] {
  try {
    const raw = window.localStorage.getItem(diffCommentsStorageKey(userKey));
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];
    const validKinds = new Set<DiffCommentKind>(["fix", "question", "suggestion"]);
    return parsed
      .filter((item): item is DiffReviewComment => {
        if (!item || typeof item !== "object") return false;
        const c = item as Partial<DiffReviewComment>;
        return (
          typeof c.id === "string" &&
          typeof c.panelId === "string" &&
          typeof c.filePath === "string" &&
          typeof c.body === "string" &&
          Boolean(c.kind && validKinds.has(c.kind))
        );
      })
      .slice(0, MAX_DIFF_COMMENTS_PER_USER)
      .map((c) => ({
        ...c,
        sourceRef: typeof c.sourceRef === "string" ? c.sourceRef : "",
        side: c.side === "old" ? "old" : "new",
        lineNo: typeof c.lineNo === "number" && Number.isFinite(c.lineNo) ? c.lineNo : null,
        codeLine: typeof c.codeLine === "string" ? c.codeLine.slice(0, 400) : "",
        body: c.body.trim().slice(0, 1000),
        status: c.status === "sent" ? "sent" : "draft",
        createdAt: typeof c.createdAt === "number" && Number.isFinite(c.createdAt) ? c.createdAt : Date.now(),
      }));
  } catch {
    return [];
  }
}

export function saveDiffComments(
  userKey: string | null | undefined,
  comments: DiffReviewComment[],
): void {
  try {
    window.localStorage.setItem(
      diffCommentsStorageKey(userKey),
      JSON.stringify(comments.slice(0, MAX_DIFF_COMMENTS_PER_USER)),
    );
  } catch {
    /* ignore storage quota errors */
  }
}

export function createDiffReviewComment(input: {
  panelId: string;
  sourceRef: string;
  filePath: string;
  side: DiffCommentSide;
  lineNo: number | null;
  codeLine: string;
  kind: DiffCommentKind;
  body: string;
  now?: number;
}): DiffReviewComment | null {
  const cleanBody = input.body.trim();
  if (!cleanBody) return null;
  const now = input.now ?? Date.now();
  return {
    id: `drc_${now.toString(36)}_${Math.random().toString(36).slice(2, 7)}`,
    panelId: input.panelId,
    sourceRef: input.sourceRef.trim(),
    filePath: input.filePath.trim() || "changes",
    side: input.side,
    lineNo: input.lineNo,
    codeLine: input.codeLine.slice(0, 400),
    kind: input.kind,
    body: cleanBody.slice(0, 1000),
    status: "draft",
    createdAt: now,
  };
}

export function formatDiffReviewPrompt(
  comments: DiffReviewComment[],
  context?: { jiraKey?: string; branch?: string; title?: string },
): string {
  const drafts = comments.filter((c) => c.status === "draft");
  if (drafts.length === 0) return "";

  const grouped = new Map<string, DiffReviewComment[]>();
  for (const c of drafts) {
    const key = c.filePath || "changes";
    const list = grouped.get(key) ?? [];
    list.push(c);
    grouped.set(key, list);
  }

  const headerTags = [
    context?.jiraKey ? `[${context.jiraKey}]` : null,
    context?.branch ? `branch ${context.branch}` : null,
  ].filter(Boolean);

  const lines: string[] = [
    `${headerTags.length > 0 ? `${headerTags.join(" · ")} ` : ""}${t(diffReviewMsgs.promptHeader, { n: drafts.length })}`,
    "",
  ];

  for (const [filePath, items] of grouped.entries()) {
    const sorted = [...items].sort((a, b) => (a.lineNo ?? 0) - (b.lineNo ?? 0));
    lines.push(t(diffReviewMsgs.promptFile, { path: filePath }));
    for (const item of sorted) {
      const sideLabel = item.side === "old" ? t(diffReviewMsgs.promptSideOld) : t(diffReviewMsgs.promptSideNew);
      const loc =
        item.lineNo !== null
          ? t(diffReviewMsgs.promptLineLoc, { line: item.lineNo, side: sideLabel })
          : item.side === "old"
            ? t(diffReviewMsgs.promptSideLocOld)
            : t(diffReviewMsgs.promptSideLocNew);
      lines.push(`- [${getKindLabel(item.kind)}] ${loc}: ${item.body}`);
      if (item.codeLine.trim()) {
        lines.push(`  \`${item.codeLine.trim().slice(0, 180)}\``);
      }
    }
    lines.push("");
  }

  lines.push(t(diffReviewMsgs.promptFooter));
  return lines.join("\n").trim();
}

export type DiffFilePriority = "core" | "test" | "noise";

const NOISE_FILE_RE =
  /(?:^|\/)(?:package-lock\.json|yarn\.lock|pnpm-lock\.yaml|bun\.lockb?|cargo\.lock|poetry\.lock|go\.sum|composer\.lock)$|\.snap$|\.min\.(?:js|css)$|\.map$|\.generated\.(?:ts|js|tsx|jsx)$|(?:^|\/)(?:dist|build|coverage)\//i;
const TEST_FILE_RE =
  /(?:\.|_|-)(?:test|spec)\.(?:ts|tsx|js|jsx|mjs|cjs|py|go|rb)$|(?:^|\/)(?:__tests__|tests|specs)\//i;

export function classifyDiffFile(filePath: string): DiffFilePriority {
  const normalized = String(filePath || "").replace(/\\/g, "/");
  if (!normalized) return "core";
  if (NOISE_FILE_RE.test(normalized)) return "noise";
  if (TEST_FILE_RE.test(normalized)) return "test";
  return "core";
}

export function viewedFilesStorageKey(userKey?: string | null, scopeKey = "local"): string {
  const user = (userKey || "anon").trim().toLowerCase() || "anon";
  const scope = (scopeKey || "local").trim().toLowerCase().slice(0, 80) || "local";
  return `agentos.diff_viewed.v1.${user}.${scope}`;
}

export function loadViewedFiles(userKey?: string | null, scopeKey = "local"): string[] {
  try {
    const raw = window.localStorage.getItem(viewedFilesStorageKey(userKey, scopeKey));
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed)
      ? parsed.filter((x): x is string => typeof x === "string").slice(0, 300)
      : [];
  } catch {
    return [];
  }
}

export function saveViewedFiles(
  userKey: string | null | undefined,
  scopeKey: string,
  paths: string[],
): void {
  try {
    window.localStorage.setItem(
      viewedFilesStorageKey(userKey, scopeKey),
      JSON.stringify(Array.from(new Set(paths)).slice(0, 300)),
    );
  } catch {
    /* ignore storage quota errors */
  }
}

export function formatOpenThreadsPrompt(
  threads: Array<{
    filePath?: string | null;
    lineNo?: number | null;
    authorName: string;
    body: string;
  }>,
  context?: { jiraKey?: string; mrIid?: number; branch?: string },
): string {
  if (threads.length === 0) return "";
  const headerTags = [
    context?.jiraKey ? `[${context.jiraKey}]` : null,
    context?.mrIid ? `MR !${context.mrIid}` : null,
    context?.branch ? `branch ${context.branch}` : null,
  ].filter(Boolean);
  const lines = [
    `${headerTags.length > 0 ? `${headerTags.join(" · ")} ` : ""}Please address ${threads.length} open MR review comment(s):`,
    "",
  ];
  for (const th of threads) {
    const loc = th.filePath
      ? `\`${th.filePath}${th.lineNo ? `:${th.lineNo}` : ""}\``
      : "general";
    lines.push(`- ${loc} (${th.authorName}): ${th.body.trim().slice(0, 800)}`);
  }
  lines.push("", t(diffReviewMsgs.promptFooter));
  return lines.join("\n").trim();
}

export function formatCiFailurePrompt(input: {
  jiraKey?: string;
  mrIid?: number;
  branch?: string;
  jobName: string;
  stage?: string;
  logExcerpt: string;
}): string {
  const headerTags = [
    input.jiraKey ? `[${input.jiraKey}]` : null,
    input.mrIid ? `MR !${input.mrIid}` : null,
    input.branch ? `branch ${input.branch}` : null,
  ].filter(Boolean);
  const lines = [
    `${headerTags.length > 0 ? `${headerTags.join(" · ")} ` : ""}CI job \`${input.jobName}\`${input.stage ? ` (${input.stage})` : ""} failed. Please analyze and fix the root cause:`,
    "",
    "```text",
    input.logExcerpt.trim().slice(-4000),
    "```",
    "",
    t(diffReviewMsgs.promptFooter),
  ];
  return lines.join("\n").trim();
}

export function formatAskOnLinePrompt(input: {
  jiraKey?: string;
  mrIid?: number;
  filePath: string;
  lineNo: number | null;
  codeLine: string;
  question: string;
}): string {
  const loc = `${input.filePath}${input.lineNo !== null ? `:${input.lineNo}` : ""}`;
  const headerTags = [
    input.jiraKey ? `[${input.jiraKey}]` : null,
    input.mrIid ? `MR !${input.mrIid}` : null,
  ].filter(Boolean);
  const lines = [
    `${headerTags.length > 0 ? `${headerTags.join(" · ")} ` : ""}Question about \`${loc}\`:`,
    input.codeLine.trim() ? `\`${input.codeLine.trim().slice(0, 220)}\`` : "",
    "",
    input.question.trim().slice(0, 1000),
  ].filter((x, idx, arr) => x !== "" || (idx > 0 && arr[idx - 1] !== ""));
  return lines.join("\n").trim();
}

export type MrTriageBucket = "needs_fix" | "needs_review" | "ready_merge";

export function classifyMrTriageBucket(input: {
  prState?: string | null;
  buildStatus?: string | null;
  testStatus?: string | null;
  hasConflicts?: boolean;
  openThreads?: number;
}): MrTriageBucket | null {
  const st = String(input.prState || "").toLowerCase();
  if (st === "merged" || st === "closed") return null;
  const ciFail = input.buildStatus === "failing" || input.testStatus === "failing";
  if (ciFail || input.hasConflicts || (input.openThreads ?? 0) > 0) {
    return "needs_fix";
  }
  const ciPass = input.buildStatus === "passing" && input.testStatus !== "pending";
  if (ciPass && st !== "draft") {
    return "ready_merge";
  }
  return "needs_review";
}

export function parseGitLabMrRefFromUrl(
  rawUrl?: string | null,
): { project: string; iid: number } | null {
  if (!rawUrl || typeof rawUrl !== "string") return null;
  if (/(?:^|\/)(?:\.\.|%2e%2e|%2e\.|\.%2e)(?:\/|$|\?|#)/i.test(rawUrl)) return null;
  const safe = sanitizeSafeHttpUrl(rawUrl);
  if (!safe) return null;
  try {
    const parsed = new URL(safe);
    const m = parsed.pathname.match(/^\/(.+?)\/-\/merge_requests\/(\d+)(?:\/|$)/i);
    if (!m) return null;
    const project = decodeURIComponent(m[1]).replace(/^\/+|\/+$/g, "");
    const segments = project.split("/");
    if (
      !project ||
      segments.some((seg) => !seg || seg === "." || seg === ".." || /\s/.test(seg))
    ) {
      return null;
    }
    const iid = Number.parseInt(m[2], 10);
    if (!Number.isInteger(iid) || iid <= 0) return null;
    return { project, iid };
  } catch {
    return null;
  }
}

export function parseGitLabMrIidFromUrl(rawUrl?: string | null): number | null {
  return parseGitLabMrRefFromUrl(rawUrl)?.iid ?? null;
}



