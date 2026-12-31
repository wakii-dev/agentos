import { useCallback, useEffect, useMemo, useState } from "react";
import { t, useLocale } from "@/lib/i18n";
import type { BotTask, PendingGate } from "@/lib/companyTypes";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";
import { parseUnifiedDiff } from "@/lib/gitDiff";
import {
  fetchGateDiffSummary,
  fetchGitCommitDiff,
  fetchGitCommitFeed,
  type GateDiffSummary,
  type GitCommitDiff,
  type GitCommitItem,
} from "@/lib/session";
import { deskOsMsgs } from "./deskMessages";
import type { TaskChatPanelItem } from "./vrTaskChatGrid";

export interface VRTaskPanelDiffBodyProps {
  panel: TaskChatPanelItem;
  linkedGate?: PendingGate | null;
  linkedTasks: BotTask[];
  onResolveGate: (gate: PendingGate, resolution: string) => Promise<void>;
  onTaskAction?: (kind: "retry" | "force" | "cancel", task: BotTask) => Promise<void>;
}

export function VRTaskPanelDiffBody({
  panel,
  linkedGate,
  linkedTasks,
  onResolveGate,
  onTaskAction,
}: VRTaskPanelDiffBodyProps) {
  useLocale();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [gateSummary, setGateSummary] = useState<GateDiffSummary | null>(null);
  const [commits, setCommits] = useState<GitCommitItem[]>([]);
  const [expandedHash, setExpandedHash] = useState<string | null>(null);
  const [diffCache, setDiffCache] = useState<Record<string, GitCommitDiff>>({});
  const [loadingDiffHash, setLoadingDiffHash] = useState<string | null>(null);
  const [busyGate, setBusyGate] = useState(false);
  const [busyTaskId, setBusyTaskId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const jobs: Promise<void>[] = [];
      if (linkedGate && typeof fetchGateDiffSummary === "function") {
        jobs.push(
          fetchGateDiffSummary(
            linkedGate.gateId,
            panel.repo ? { repoPath: panel.repo } : undefined,
          )
            .then((res) => setGateSummary(res))
            .catch(() => setGateSummary(null)),
        );
      } else {
        setGateSummary(null);
      }

      if (typeof fetchGitCommitFeed === "function") {
        jobs.push(
          fetchGitCommitFeed({
            ...(panel.repo ? { repoPath: panel.repo } : {}),
            limit: 12,
          }).then((res) => {
            const list = Array.isArray(res?.commits) ? res.commits : [];
            setCommits(list);
          }),
        );
      } else {
        setCommits([]);
      }
      await Promise.all(jobs);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [linkedGate, panel.repo]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const matchedCommits = useMemo(() => {
    if (!panel.jiraKey) return commits.slice(0, 6);
    const keyUpper = panel.jiraKey.toUpperCase();
    const hits = commits.filter(
      (c) =>
        c.subject.toUpperCase().includes(keyUpper) ||
        c.refs.some((r) => r.toUpperCase().includes(keyUpper)),
    );
    return hits.length > 0 ? hits : commits.slice(0, 5);
  }, [commits, panel.jiraKey]);

  const handleToggleCommit = async (hash: string) => {
    if (expandedHash === hash) {
      setExpandedHash(null);
      return;
    }
    setExpandedHash(hash);
    if (diffCache[hash] || typeof fetchGitCommitDiff !== "function") return;
    setLoadingDiffHash(hash);
    try {
      const res = await fetchGitCommitDiff(
        hash,
        panel.repo ? { repoPath: panel.repo } : undefined,
      );
      setDiffCache((prev) => ({ ...prev, [hash]: res }));
    } catch (err) {
      setDiffCache((prev) => ({
        ...prev,
        [hash]: {
          available: false,
          hash,
          patchExcerpt: "",
          truncated: false,
          reason: err instanceof Error ? err.message : String(err),
        },
      }));
    } finally {
      setLoadingDiffHash((cur) => (cur === hash ? null : cur));
    }
  };

  const handleGateDecision = async (resolution: "approve" | "reject") => {
    if (!linkedGate) return;
    setBusyGate(true);
    try {
      await onResolveGate(linkedGate, resolution);
    } finally {
      setBusyGate(false);
    }
  };

  const handleRunTaskAction = async (kind: "retry" | "cancel", task: BotTask) => {
    if (!onTaskAction) return;
    setBusyTaskId(task.taskId);
    try {
      await onTaskAction(kind, task);
    } finally {
      setBusyTaskId((cur) => (cur === task.taskId ? null : cur));
    }
  };

  const hasContent = Boolean(linkedGate) || linkedTasks.length > 0 || matchedCommits.length > 0;

  return (
    <div
      className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-1 py-1"
      data-testid={`desk-os-panel-diff-body-${panel.id}`}
    >
      <div className="flex items-center justify-between gap-2 border-b border-white/[0.08] pb-2">
        <div className="min-w-0 truncate text-[11px] text-slate-400">
          {panel.repo || panel.jiraKey || t(deskOsMsgs.diffCommitsHeading)}
          {panel.branch ? ` · ${panel.branch}` : ""}
        </div>
        <button
          type="button"
          onClick={() => void loadData()}
          className="shrink-0 whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-2 py-1 text-[11px] text-slate-200 hover:bg-white/[0.1]"
        >
          {t(deskOsMsgs.diffRefresh)}
        </button>
      </div>

      {loading ? (
        <div className="space-y-2 py-2" data-testid={`desk-os-panel-diff-loading-${panel.id}`}>
          <div className="h-3 w-2/3 animate-pulse rounded bg-white/[0.06]" />
          <div className="h-8 w-full animate-pulse rounded bg-white/[0.05]" />
          <div className="h-8 w-full animate-pulse rounded bg-white/[0.05]" />
          <p className="text-[11px] text-slate-500">{t(deskOsMsgs.diffLoading)}</p>
        </div>
      ) : error ? (
        <div className="space-y-2 py-3 text-xs text-rose-200">
          <p>{error}</p>
          <button
            type="button"
            onClick={() => void loadData()}
            className="rounded-md border border-white/15 bg-white/[0.06] px-2.5 py-1 text-[11px] text-white hover:bg-white/[0.12]"
          >
            {t(deskOsMsgs.diffRefresh)}
          </button>
        </div>
      ) : !hasContent ? (
        <p className="py-6 text-center text-xs text-slate-500">{t(deskOsMsgs.diffEmpty)}</p>
      ) : (
        <>
          {/* Linked Gate Diff Summary & Quick Approve/Reject */}
          {linkedGate && (
            <section className="space-y-2 border-b border-white/[0.08] pb-3">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-[11px] font-semibold text-amber-300">
                    {t(deskOsMsgs.diffGateHeading)}
                  </div>
                  <p className="mt-0.5 text-xs text-slate-100">{linkedGate.question}</p>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <button
                    type="button"
                    disabled={busyGate}
                    onClick={() => void handleGateDecision("approve")}
                    className="whitespace-nowrap rounded-md border border-emerald-400/45 bg-emerald-500/20 px-2.5 py-1 text-[11px] font-medium text-emerald-100 hover:bg-emerald-500/30 disabled:opacity-45"
                  >
                    {t(deskOsMsgs.triageApprove)}
                  </button>
                  <button
                    type="button"
                    disabled={busyGate}
                    onClick={() => void handleGateDecision("reject")}
                    className="whitespace-nowrap rounded-md border border-rose-400/40 bg-rose-500/15 px-2.5 py-1 text-[11px] font-medium text-rose-100 hover:bg-rose-500/25 disabled:opacity-45"
                  >
                    {t(deskOsMsgs.triageReject)}
                  </button>
                </div>
              </div>
              {gateSummary?.patchExcerpt && (
                <pre className="max-h-48 overflow-auto rounded-lg border border-white/[0.08] bg-[#060b16] p-2 font-mono text-[10.5px] leading-relaxed text-slate-200">
                  {gateSummary.patchExcerpt}
                </pre>
              )}
              {gateSummary?.files && gateSummary.files.length > 0 && (
                <div className="font-mono text-[10.5px] text-slate-400">
                  {gateSummary.files.slice(0, 6).map((f) => f.path).join(" · ")}
                </div>
              )}
            </section>
          )}

          {/* Linked Task Status & Retry/Cancel */}
          {linkedTasks.length > 0 && (
            <section className="space-y-1.5 border-b border-white/[0.08] pb-3">
              <div className="text-[11px] font-semibold text-slate-300">
                {t(deskOsMsgs.diffTaskHeading)}
              </div>
              <div className="divide-y divide-white/[0.06]">
                {linkedTasks.slice(0, 4).map((tk) => {
                  const bucket = normalizeDeskTaskBucket(tk.status);
                  const isBusy = busyTaskId === tk.taskId;
                  return (
                    <div
                      key={tk.taskId}
                      className="flex items-center justify-between gap-2 py-1.5 text-xs"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium text-slate-100">
                          {tk.title || tk.taskId}
                        </div>
                        <div className="text-[11px] text-slate-400">
                          <span
                            className={
                              bucket === "failed"
                                ? "text-rose-300"
                                : bucket === "active"
                                  ? "text-sky-300"
                                  : bucket === "done"
                                    ? "text-emerald-300"
                                    : "text-slate-400"
                            }
                          >
                            {tk.status}
                          </span>
                          {panel.repo ? ` · ${panel.repo}` : ""}
                        </div>
                      </div>
                      {onTaskAction && (
                        <div className="flex shrink-0 items-center gap-1">
                          {bucket === "failed" && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleRunTaskAction("retry", tk)}
                              className="whitespace-nowrap rounded-md border border-sky-400/40 bg-sky-500/20 px-2 py-1 text-[11px] text-sky-100 hover:bg-sky-500/30 disabled:opacity-45"
                            >
                              {t(deskOsMsgs.triageRetry)}
                            </button>
                          )}
                          {(bucket === "active" || bucket === "queued") && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleRunTaskAction("cancel", tk)}
                              className="whitespace-nowrap rounded-md border border-rose-400/35 bg-rose-500/15 px-2 py-1 text-[11px] text-rose-100 hover:bg-rose-500/25 disabled:opacity-45"
                            >
                              {t(deskOsMsgs.diffTaskCancel)}
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* Matching Git Commits & Expandable Unified Diff */}
          {matchedCommits.length > 0 && (
            <section className="space-y-1.5">
              <div className="text-[11px] font-semibold text-slate-300">
                {t(deskOsMsgs.diffCommitsHeading)}
              </div>
              <div className="divide-y divide-white/[0.06]">
                {matchedCommits.map((c) => {
                  const isOpen = expandedHash === c.hash;
                  const cached = diffCache[c.hash];
                  const fileBlocks = cached?.patchExcerpt ? parseUnifiedDiff(cached.patchExcerpt) : [];
                  return (
                    <div key={c.hash} className="py-1.5">
                      <button
                        type="button"
                        onClick={() => void handleToggleCommit(c.hash)}
                        className="flex w-full items-center justify-between gap-2 text-left hover:text-sky-200"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-xs font-medium text-slate-100">
                            {c.subject}
                          </div>
                          <div className="font-mono text-[10.5px] tabular-nums text-slate-400">
                            {`${c.shortHash} · ${c.author}`}
                          </div>
                        </div>
                        <span className="shrink-0 font-mono text-[10.5px] text-slate-400">
                          {isOpen ? "−" : "+"}
                        </span>
                      </button>
                      {isOpen && (
                        <div className="mt-2 overflow-hidden rounded-lg border border-white/[0.08] bg-[#060b16]">
                          {loadingDiffHash === c.hash ? (
                            <p className="p-2 text-[11px] text-slate-500">
                              {t(deskOsMsgs.diffLoading)}
                            </p>
                          ) : !cached?.patchExcerpt ? (
                            <p className="p-2 text-[11px] text-slate-500">
                              {cached?.reason || t(deskOsMsgs.diffNoPatch)}
                            </p>
                          ) : (
                            <div className="max-h-56 overflow-auto p-2 font-mono text-[10.5px] leading-relaxed">
                              {fileBlocks.map((block) => (
                                <div key={`${c.hash}-${block.path}`} className="mb-2 last:mb-0">
                                  <div className="mb-1 flex items-center justify-between gap-2 text-[10.5px] text-sky-300">
                                    <span className="truncate">{block.path}</span>
                                    <span className="shrink-0 tabular-nums text-slate-400">
                                      {`+${block.insertions} -${block.deletions}`}
                                    </span>
                                  </div>
                                  <pre className="whitespace-pre">
                                    {block.lines.slice(0, 120).map((line, i) => (
                                      <div
                                        key={`${c.hash}-${block.path}-${i}`}
                                        className={
                                          line.kind === "add"
                                            ? "bg-emerald-500/10 text-emerald-200"
                                            : line.kind === "del"
                                              ? "bg-rose-500/10 text-rose-200"
                                              : line.kind === "hunk" || line.kind === "meta"
                                                ? "text-sky-300"
                                                : "text-slate-300"
                                        }
                                      >
                                        {line.text}
                                      </div>
                                    ))}
                                  </pre>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
