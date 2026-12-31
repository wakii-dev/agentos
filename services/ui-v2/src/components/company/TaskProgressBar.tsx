import type { BotTask } from "@/lib/companyTypes";

export interface SubtaskProgress {
  completed: number;
  total: number;
  percent: number;
  hasFailure: boolean;
}

export interface MarkdownChecklistItem {
  index: number;
  lineIndex: number;
  checked: boolean;
  text: string;
}

const DONE_STATUS_RE = /^(done|completed|complete|ok|resolved|approved|closed|finished)$/i;
const FAILED_STATUS_RE = /^(failed|fail|error|err|cancelled|canceled|blocked|escalated)$/i;
const CHECKLIST_ITEM_RE = /^\s*(?:[-*+]|\d+\.)\s+\[([ xX])\]\s+.+$/gm;
const CHECKLIST_LINE_RE = /^(\s*(?:[-*+]|\d+\.)\s+\[)([ xX])(\]\s+)(.+)$/;

export function isSubtaskDoneStatus(status?: string | null): boolean {
  return Boolean(status && DONE_STATUS_RE.test(status.trim()));
}

export function isSubtaskFailedStatus(status?: string | null): boolean {
  return Boolean(status && FAILED_STATUS_RE.test(status.trim()));
}

export function clampPercent(completed: number, total: number): number {
  if (total <= 0) return 0;
  return Math.max(0, Math.min(100, Math.round((completed / total) * 100)));
}

export function makeSubtaskProgress(
  completed: number,
  total: number,
  hasFailure = false,
): SubtaskProgress | null {
  if (total <= 0) return null;
  const safeCompleted = Math.max(0, Math.min(total, completed));
  return {
    completed: safeCompleted,
    total,
    percent: clampPercent(safeCompleted, total),
    hasFailure,
  };
}

export function extractMarkdownChecklist(text?: string | null): { completed: number; total: number } {
  if (!text) return { completed: 0, total: 0 };
  let total = 0;
  let completed = 0;
  for (const match of text.matchAll(CHECKLIST_ITEM_RE)) {
    total += 1;
    if (match[1].toLowerCase() === "x") {
      completed += 1;
    }
  }
  return { completed, total };
}

export function parseMarkdownChecklistItems(text?: string | null): MarkdownChecklistItem[] {
  if (!text) return [];
  const lines = text.split(/\r?\n/);
  const items: MarkdownChecklistItem[] = [];
  for (let lineIndex = 0; lineIndex < lines.length; lineIndex += 1) {
    const match = CHECKLIST_LINE_RE.exec(lines[lineIndex]);
    if (!match) continue;
    items.push({
      index: items.length,
      lineIndex,
      checked: match[2].toLowerCase() === "x",
      text: match[4].trim(),
    });
  }
  return items;
}

export function toggleMarkdownChecklistItem(text: string, targetIndex: number): string {
  if (!text || targetIndex < 0) return text;
  const lines = text.split(/\r?\n/);
  let currentIdx = 0;
  for (let i = 0; i < lines.length; i += 1) {
    const match = CHECKLIST_LINE_RE.exec(lines[i]);
    if (!match) continue;
    if (currentIdx === targetIndex) {
      const nextMark = match[2].toLowerCase() === "x" ? " " : "x";
      lines[i] = `${match[1]}${nextMark}${match[3]}${match[4]}`;
      return lines.join("\n");
    }
    currentIdx += 1;
  }
  return text;
}

export function appendMarkdownChecklistItem(text: string | undefined | null, rawLabel: string): string {
  const clean = rawLabel.replace(/\s+/g, " ").trim();
  if (!clean) return text ?? "";
  const base = (text ?? "").trimEnd();
  return base ? `${base}\n- [ ] ${clean}` : `- [ ] ${clean}`;
}

export function removeMarkdownChecklistItem(text: string, targetIndex: number): string {
  if (!text || targetIndex < 0) return text;
  const lines = text.split(/\r?\n/);
  let currentIdx = 0;
  for (let i = 0; i < lines.length; i += 1) {
    if (!CHECKLIST_LINE_RE.test(lines[i])) continue;
    if (currentIdx === targetIndex) {
      lines.splice(i, 1);
      return lines.join("\n").replace(/^\n+|\n+$/g, "");
    }
    currentIdx += 1;
  }
  return text;
}

export function extractNonChecklistSummary(text?: string | null): string {
  if (!text) return "";
  return text
    .split(/\r?\n/)
    .filter((line) => !CHECKLIST_LINE_RE.test(line))
    .join("\n")
    .trim();
}

export const TASK_SPEC_OVERRIDES_KEY = "agentos.task_spec_overrides.v1";
export const TASK_SPEC_OVERRIDES_EVENT = "agentos:task-spec-overrides";

export function loadTaskSpecOverrides(): Record<string, string> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(TASK_SPEC_OVERRIDES_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(parsed)) {
      if (typeof v === "string") out[k] = v;
    }
    return out;
  } catch {
    return {};
  }
}

export function saveTaskSpecOverrides(next: Record<string, string>): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(TASK_SPEC_OVERRIDES_KEY, JSON.stringify(next));
    window.dispatchEvent(new CustomEvent(TASK_SPEC_OVERRIDES_EVENT, { detail: next }));
  } catch {
    /* ignore storage quota failures */
  }
}

export function setTaskSpecOverride(taskId: string, spec: string): Record<string, string> {
  const updated = { ...loadTaskSpecOverrides(), [taskId]: spec };
  saveTaskSpecOverrides(updated);
  return updated;
}

/**
 * Computes real subtask progress for a BotTask from:
 * 1. Markdown checklist items inside `task.spec` (`- [x]` / `- [ ]`)
 * 2. Child tasks in the DAG whose `deps` reference `task.taskId`
 * 3. Prerequisite tasks listed in `task.deps`
 * Returns `null` when the task has no subtasks to track.
 */
export function computeTaskSubtaskProgress(
  task: BotTask,
  allTasks?: BotTask[],
): SubtaskProgress | null {
  const checklist = extractMarkdownChecklist(task.spec);
  if (checklist.total > 0) {
    return makeSubtaskProgress(
      checklist.completed,
      checklist.total,
      isSubtaskFailedStatus(task.status),
    );
  }

  if (allTasks && allTasks.length > 0) {
    const childTasks = allTasks.filter(
      (t) => t.taskId !== task.taskId && Array.isArray(t.deps) && t.deps.includes(task.taskId),
    );
    if (childTasks.length > 0) {
      const completed = childTasks.filter((t) => isSubtaskDoneStatus(t.status)).length;
      const hasFailure = childTasks.some((t) => isSubtaskFailedStatus(t.status));
      return makeSubtaskProgress(completed, childTasks.length, hasFailure);
    }

    if (Array.isArray(task.deps) && task.deps.length > 0) {
      const taskById = new Map(allTasks.map((t) => [t.taskId, t]));
      let completed = 0;
      let hasFailure = false;
      for (const depId of task.deps) {
        const dep = taskById.get(depId);
        if (!dep) continue;
        if (isSubtaskDoneStatus(dep.status)) completed += 1;
        if (isSubtaskFailedStatus(dep.status)) hasFailure = true;
      }
      return makeSubtaskProgress(completed, task.deps.length, hasFailure);
    }
  }

  return null;
}

/**
 * Computes completion percentage across DAG phases in TicketBoard.
 */
export function computePhaseProgress(
  phases: Array<{ status?: string | null; approved?: boolean }>,
): SubtaskProgress | null {
  if (!phases || phases.length === 0) return null;
  let completed = 0;
  let hasFailure = false;
  for (const ph of phases) {
    if (ph.approved || isSubtaskDoneStatus(ph.status)) {
      completed += 1;
    }
    if (isSubtaskFailedStatus(ph.status)) {
      hasFailure = true;
    }
  }
  return makeSubtaskProgress(completed, phases.length, hasFailure);
}

/**
 * Computes real-time subtask progress for a Task Chat panel header from:
 * - Interactive panel subtasks stored on the Task Chat panel
 * - Markdown checklist items (`- [x]` / `- [ ]`) in live team messages
 * - BA/Dev blocker question items (`resolutionStatus === "resolved"`)
 * - Linked bot tasks (either their spec checklists or task completion statuses)
 */
export function computePanelSubtaskProgress(input: {
  panelSubtasks?: Array<{ done: boolean }>;
  threadMsgs?: Array<{
    kind?: string;
    body?: string;
    resolutionStatus?: string;
  }>;
  panelTasks?: BotTask[];
}): SubtaskProgress | null {
  let completed = 0;
  let total = 0;
  let hasFailure = false;

  for (const sub of input.panelSubtasks ?? []) {
    total += 1;
    if (sub.done) completed += 1;
  }

  for (const msg of input.threadMsgs ?? []) {
    const cl = extractMarkdownChecklist(msg.body);
    if (cl.total > 0) {
      completed += cl.completed;
      total += cl.total;
    }
    if (msg.kind === "question") {
      total += 1;
      if (msg.resolutionStatus === "resolved") {
        completed += 1;
      }
    }
  }

  for (const tk of input.panelTasks ?? []) {
    const taskCl = extractMarkdownChecklist(tk.spec);
    if (taskCl.total > 0) {
      completed += taskCl.completed;
      total += taskCl.total;
    }
    if (isSubtaskFailedStatus(tk.status)) {
      hasFailure = true;
    }
  }

  if (total === 0 && input.panelTasks && input.panelTasks.length > 0) {
    for (const tk of input.panelTasks) {
      total += 1;
      if (isSubtaskDoneStatus(tk.status)) completed += 1;
      if (isSubtaskFailedStatus(tk.status)) hasFailure = true;
    }
  }

  return makeSubtaskProgress(completed, total, hasFailure);
}

export interface TaskProgressBarProps {
  completed: number;
  total: number;
  percent?: number;
  hasFailure?: boolean;
  compact?: boolean;
  className?: string;
  testId?: string;
  ariaLabel?: string;
}

export function TaskProgressBar({
  completed,
  total,
  percent,
  hasFailure = false,
  compact = false,
  className = "",
  testId = "task-progress-bar",
  ariaLabel,
}: TaskProgressBarProps) {
  if (total <= 0) return null;
  const safeCompleted = Math.max(0, Math.min(total, completed));
  const pct = percent !== undefined ? Math.max(0, Math.min(100, Math.round(percent))) : clampPercent(safeCompleted, total);
  const isComplete = pct >= 100;

  const fillClass = isComplete
    ? "bg-emerald-400"
    : hasFailure
      ? "bg-rose-400"
      : pct > 0
        ? "bg-sky-400"
        : "bg-slate-500/60";

  const textClass = isComplete
    ? "text-emerald-300"
    : hasFailure
      ? "text-rose-300"
      : pct > 0
        ? "text-sky-200"
        : "text-slate-400";

  return (
    <div
      className={`flex shrink-0 items-center gap-1.5 ${className}`}
      data-testid={testId}
      data-percent={pct}
      data-completed={safeCompleted}
      data-total={total}
    >
      <div
        role="progressbar"
        aria-valuenow={pct}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={ariaLabel || `${safeCompleted}/${total} (${pct}%)`}
        className={`relative overflow-hidden rounded-full bg-white/[0.08] ${
          compact ? "h-1.5 w-14" : "h-1.5 w-20"
        }`}
      >
        <div
          className={`h-full rounded-full transition-[width] duration-300 ease-out ${fillClass}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className={`font-mono tabular-nums ${compact ? "text-[9.5px]" : "text-[10.5px]"} ${textClass}`}>
        {compact ? `${pct}%` : `${safeCompleted}/${total} · ${pct}%`}
      </span>
    </div>
  );
}
