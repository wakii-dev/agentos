/**
 * Per-source health of a Live session (LIVEFIX, rules G0 invariant 4: degrade to something a person can resolve).
 *
 * Live reads five sources: the roster (`/workers`), the value summary (`/metrics/value/summary`), the run
 * history (`/v2/runs`), pending approvals (`/approvals`) and the event stream (`/runs/stream`). The platform
 * guards them differently (the summary needs `metrics.read`, the stream `sse.run`, both finance roles only), so
 * a signed-in user can legitimately be refused one of them while the others work. Each source therefore fails on
 * its own:
 *
 *   401   the session is gone: the whole session goes to the error state `unauthorized` (the existing login flow)
 *   403   that source is N/A with the calm reason "Không có quyền xem …"; it is not asked again this session
 *   network / 5xx / 408 / 429   N/A + retry with exponential backoff and jitter
 *   other 4xx, a body that is not the expected shape   N/A, no fast retry
 *
 * Nothing is made up for a source that cannot be read: its fields stay missing in the feed / null in the store.
 * The issues live in this small store so the shell can say why (`ui/shell/LiveSourceNotice.tsx`).
 */
import { create } from "zustand";
import { defineMessages, t } from "@/i18n";
import { SseHttpError } from "./liveSse";

export type LiveSource = "workers" | "summary" | "runs" | "approvals" | "stream";
/** forbidden = 403 · unavailable = could not be read · partial = only part of a list was read. */
export type SourceIssue = "forbidden" | "unavailable" | "partial";

/** The order the sources are listed in. */
export const LIVE_SOURCES: readonly LiveSource[] = ["workers", "summary", "runs", "approvals", "stream"];

const WHAT = defineMessages({
  workers: { vi: "danh sách nhân sự", en: "the worker roster" },
  summary: { vi: "chỉ số chi phí và giá trị", en: "cost and value metrics" },
  runs: { vi: "lịch sử chạy", en: "run history" },
  approvals: { vi: "các yêu cầu chờ duyệt", en: "pending approvals" },
  stream: { vi: "luồng sự kiện trực tiếp", en: "the live event stream" },
});

export const SOURCE_MSG = defineMessages({
  forbidden: { vi: "Không có quyền xem {what}", en: "No permission to view {what}" },
  unavailable: { vi: "Chưa đọc được {what}", en: "Could not read {what} yet" },
  partial: { vi: "Chỉ đọc được một phần {what}", en: "Only part of {what} could be read" },
  several: { vi: "Một số số liệu chưa xem được ({n})", en: "Some figures are not available ({n})" },
});

/** The reason for one source, in the active language. */
export function issueText(source: LiveSource, issue: SourceIssue): string {
  return t(SOURCE_MSG[issue], { what: t(WHAT[source]) });
}

export interface SourceIssueRow { source: LiveSource; issue: SourceIssue; text: string }

export function issueRows(issues: Partial<Record<LiveSource, SourceIssue>>): SourceIssueRow[] {
  return LIVE_SOURCES.flatMap((source) => {
    const issue = issues[source];
    return issue ? [{ source, issue, text: issueText(source, issue) }] : [];
  });
}

interface LiveSourcesState {
  issues: Partial<Record<LiveSource, SourceIssue>>;
  /** `null` clears the issue. Does nothing (no new state) when it is already so. */
  report(source: LiveSource, issue: SourceIssue | null): void;
  reset(): void;
}

export const useLiveSources = create<LiveSourcesState>()((set, get) => ({
  issues: {},
  report: (source, issue) => {
    const prev = get().issues;
    if ((prev[source] ?? null) === issue) return;
    const next = { ...prev };
    if (issue === null) delete next[source];
    else next[source] = issue;
    set({ issues: next });
  },
  reset: () => { if (Object.keys(get().issues).length > 0) set({ issues: {} }); },
}));

// ── Failure classes ──────────────────────────────────────────────────────────────────────────────

export type Failure = "unauthorized" | "forbidden" | "transient" | "permanent";

export function failureOf(err: unknown): Failure {
  if (err instanceof SseHttpError) {
    const s = err.status;
    if (s === 401) return "unauthorized";
    if (s === 403) return "forbidden";
    return s >= 500 || s === 408 || s === 429 ? "transient" : "permanent";
  }
  if (err instanceof SyntaxError) return "permanent"; // a 200 whose body is not JSON
  if (err instanceof Error && err.message === "bad_payload") return "permanent";
  return "transient"; // fetch rejected: network down, DNS, reset
}

export function issueOf(failure: Failure): SourceIssue {
  return failure === "forbidden" ? "forbidden" : "unavailable";
}

// ── Retry ────────────────────────────────────────────────────────────────────────────────────────

/** Backoff with jitter: 1 s, 2 s, 4 s … up to `maxMs`; the delay is drawn from the upper half of that. */
export function retryDelayMs(attempt: number, maxMs: number, jitter: () => number = Math.random): number {
  const base = Math.min(maxMs, 1_000 * 2 ** Math.min(attempt, 10));
  return base / 2 + jitter() * (base / 2);
}

/** Resolves after `ms`, or at once when `signal` aborts. */
export function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise<void>((resolve) => {
    if (signal.aborted) { resolve(); return; }
    const timer = setTimeout(() => { signal.removeEventListener("abort", stop); resolve(); }, ms);
    const stop = () => { clearTimeout(timer); resolve(); };
    signal.addEventListener("abort", stop, { once: true });
  });
}

export interface RetryOptions {
  /** Attempts in all (1 = no retry). */
  maxAttempts: number;
  maxDelayMs: number;
  signal: AbortSignal;
  jitter?: () => number;
  /** Called before each wait, with the failure that caused it. */
  onRetry?: (err: unknown, attempt: number) => void;
}

/** Runs `fn`; a transient failure is retried with backoff + jitter, anything else (or the last attempt) throws. */
export async function retryTransient<T>(fn: () => Promise<T>, opts: RetryOptions): Promise<T> {
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await fn();
    } catch (err) {
      if (opts.signal.aborted || failureOf(err) !== "transient" || attempt + 1 >= opts.maxAttempts) throw err;
      opts.onRetry?.(err, attempt);
      await sleep(retryDelayMs(attempt, opts.maxDelayMs, opts.jitter), opts.signal);
      if (opts.signal.aborted) throw err;
    }
  }
}
