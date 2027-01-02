import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { t, useLocale } from "@/lib/i18n";
import type { BotTask, PendingGate } from "@/lib/companyTypes";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";
import {
  createDiffReviewComment,
  formatDiffReviewPrompt,
  loadDiffComments,
  saveDiffComments,
  type DiffCommentKind,
  type DiffCommentSide,
  type DiffReviewComment,
} from "@/lib/diffReview";
import { parseUnifiedDiff, type DiffFileBlock } from "@/lib/gitDiff";
import {
  commitAndPushGitChanges,
  fetchGateDiffSummary,
  fetchGitCommitDiff,
  fetchGitCommitFeed,
  fetchGitWorkingTree,
  fetchLocalRepoChecks,
  runLocalRepoCheck,
  syncGitBranch,
  type GateDiffSummary,
  type GitCommitDiff,
  type GitCommitItem,
  type GitWorkingTree,
  type LocalCheckOption,
  type LocalCheckRunResult,
} from "@/lib/session";
import { deskOsMsgs } from "./deskMessages";
import { VRReviewWorkbenchModal } from "./VRReviewWorkbenchModal";
import type { TaskChatPanelItem } from "./vrTaskChatGrid";

export interface VRTaskPanelDiffBodyProps {
  userKey?: string | null;
  panel: TaskChatPanelItem;
  linkedGate?: PendingGate | null;
  linkedTasks: BotTask[];
  onResolveGate: (gate: PendingGate, resolution: string) => Promise<void>;
  onTaskAction?: (kind: "retry" | "force" | "cancel", task: BotTask) => Promise<void>;
  onSendReviewToAi?: (prompt: string, commentCount: number) => void;
  onNotify?: (msg: string) => void;
  autoOpenWorkbenchVersion?: number;
}

type DiffViewMode = "unified" | "split";

type ActiveDraftTarget = {
  sourceRef: string;
  filePath: string;
  side: DiffCommentSide;
  lineNo: number | null;
  codeLine: string;
  targetKey: string;
};

function kindLabel(kind: DiffCommentKind): string {
  if (kind === "question") return t(deskOsMsgs.diffKindQuestion);
  if (kind === "suggestion") return t(deskOsMsgs.diffKindSuggestion);
  return t(deskOsMsgs.diffKindFix);
}

function kindTextClass(kind: DiffCommentKind): string {
  if (kind === "question") return "text-hud-amber";
  if (kind === "suggestion") return "text-hud-cyan";
  return "text-hud-red";
}

export function VRTaskPanelDiffBody({
  userKey,
  panel,
  linkedGate,
  linkedTasks,
  onResolveGate,
  onTaskAction,
  onSendReviewToAi,
  onNotify,
  autoOpenWorkbenchVersion = 0,
}: VRTaskPanelDiffBodyProps) {
  useLocale();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedRepoPath, setSelectedRepoPath] = useState<string>(panel.repo || "");
  const [workingTree, setWorkingTree] = useState<GitWorkingTree | null>(null);
  const [gateSummary, setGateSummary] = useState<GateDiffSummary | null>(null);
  const [commits, setCommits] = useState<GitCommitItem[]>([]);
  const [expandedHash, setExpandedHash] = useState<string | null>(null);
  const [diffCache, setDiffCache] = useState<Record<string, GitCommitDiff>>({});
  const [loadingDiffHash, setLoadingDiffHash] = useState<string | null>(null);
  const [busyGate, setBusyGate] = useState(false);
  const [busyTaskId, setBusyTaskId] = useState<string | null>(null);

  const [commitDrawerOpen, setCommitDrawerOpen] = useState(false);
  const [commitMessage, setCommitMessage] = useState(
    panel.jiraKey ? `${panel.jiraKey}: ${panel.title}` : panel.title,
  );
  const [commitBranch, setCommitBranch] = useState(panel.branch || "");
  const [commitCreateBranch, setCommitCreateBranch] = useState(false);
  const [commitPush, setCommitPush] = useState(true);
  const [commitBusy, setCommitBusy] = useState(false);
  const [commitError, setCommitError] = useState("");
  const [selectedCommitFiles, setSelectedCommitFiles] = useState<Set<string>>(new Set());
  const [syncingGit, setSyncingGit] = useState(false);

  const [availableChecks, setAvailableChecks] = useState<LocalCheckOption[]>([]);
  const [selectedCheckId, setSelectedCheckId] = useState<string>("");
  const [runningCheck, setRunningCheck] = useState(false);
  const [lastCheckResult, setLastCheckResult] = useState<LocalCheckRunResult | null>(null);
  const [showCheckLogs, setShowCheckLogs] = useState(false);

  const [viewMode, setViewMode] = useState<DiffViewMode>("unified");
  const [allComments, setAllComments] = useState<DiffReviewComment[]>(() => loadDiffComments(userKey));
  const [trayOpen, setTrayOpen] = useState(true);
  const [draftTarget, setDraftTarget] = useState<ActiveDraftTarget | null>(null);
  const [draftKind, setDraftKind] = useState<DiffCommentKind>("fix");
  const [draftBody, setDraftBody] = useState("");
  const [workbenchOpen, setWorkbenchOpen] = useState(false);
  const lastWorkbenchTriggerRef = useRef(0);

  useEffect(() => {
    setSelectedRepoPath(panel.repo || "");
    setCommitMessage(panel.jiraKey ? `${panel.jiraKey}: ${panel.title}` : panel.title);
    setCommitBranch(panel.branch || "");
    setCommitDrawerOpen(false);
    setCommitError("");
  }, [panel.branch, panel.id, panel.jiraKey, panel.repo, panel.title]);

  useEffect(() => {
    if (autoOpenWorkbenchVersion > 0 && autoOpenWorkbenchVersion !== lastWorkbenchTriggerRef.current) {
      lastWorkbenchTriggerRef.current = autoOpenWorkbenchVersion;
      setWorkbenchOpen(true);
    }
  }, [autoOpenWorkbenchVersion]);

  useEffect(() => {
    setAllComments(loadDiffComments(userKey));
  }, [userKey]);

  const persistComments = useCallback(
    (updater: (prev: DiffReviewComment[]) => DiffReviewComment[]) => {
      setAllComments((prev) => {
        const next = updater(prev);
        saveDiffComments(userKey, next);
        return next;
      });
    },
    [userKey],
  );

  const panelComments = useMemo(
    () => allComments.filter((c) => c.panelId === panel.id),
    [allComments, panel.id],
  );
  const draftComments = useMemo(
    () => panelComments.filter((c) => c.status === "draft"),
    [panelComments],
  );
  const sentComments = useMemo(
    () => panelComments.filter((c) => c.status === "sent"),
    [panelComments],
  );

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    const activeRepo = selectedRepoPath || panel.repo || undefined;
    try {
      const jobs: Promise<void>[] = [];
      if (linkedGate && typeof fetchGateDiffSummary === "function") {
        jobs.push(
          fetchGateDiffSummary(
            linkedGate.gateId,
            activeRepo ? { repoPath: activeRepo } : undefined,
          )
            .then((res) => setGateSummary(res))
            .catch(() => setGateSummary(null)),
        );
      } else {
        setGateSummary(null);
      }

      if (typeof fetchGitWorkingTree === "function") {
        jobs.push(
          fetchGitWorkingTree(activeRepo ? { repoPath: activeRepo } : undefined)
            .then((wt) => {
              setWorkingTree(wt);
              if (wt.available) {
                setCommitBranch((prev) => {
                  if (prev.trim()) return prev;
                  return panel.branch || (!wt.isDefaultBranch && !wt.detached ? wt.branch : "");
                });
                setCommitCreateBranch(Boolean(wt.isDefaultBranch || wt.detached));
                setSelectedCommitFiles((prev) => {
                  if (prev.size === 0 && wt.files.length > 0) {
                    return new Set(wt.files.map((f) => f.path));
                  }
                  return prev;
                });
              }
            })
            .catch(() => setWorkingTree(null)),
        );
      } else {
        setWorkingTree(null);
      }

      if (typeof fetchGitCommitFeed === "function") {
        jobs.push(
          fetchGitCommitFeed({
            ...(activeRepo ? { repoPath: activeRepo } : {}),
            limit: 12,
          }).then((res) => {
            const list = Array.isArray(res?.commits) ? res.commits : [];
            setCommits(list);
          }),
        );
      } else {
        setCommits([]);
      }

      if (typeof fetchLocalRepoChecks === "function") {
        jobs.push(
          fetchLocalRepoChecks(activeRepo)
            .then((disc) => {
              const list = Array.isArray(disc?.checks) ? disc.checks : [];
              setAvailableChecks(list);
              if (list.length > 0) {
                setSelectedCheckId((prev) => (list.some((c) => c.id === prev) ? prev : list[0].id));
              } else {
                setSelectedCheckId("");
              }
            })
            .catch(() => setAvailableChecks([])),
        );
      } else {
        setAvailableChecks([]);
      }
      await Promise.all(jobs);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [linkedGate, panel.branch, panel.repo, selectedRepoPath]);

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

  const gateFileBlocks = useMemo(
    () => (gateSummary?.patchExcerpt ? parseUnifiedDiff(gateSummary.patchExcerpt) : []),
    [gateSummary?.patchExcerpt],
  );

  const workingTreeFileBlocks = useMemo(
    () => (workingTree?.patchExcerpt ? parseUnifiedDiff(workingTree.patchExcerpt) : []),
    [workingTree?.patchExcerpt],
  );

  const handleToggleCommit = async (hash: string) => {
    if (expandedHash === hash) {
      setExpandedHash(null);
      return;
    }
    setExpandedHash(hash);
    if (diffCache[hash] || typeof fetchGitCommitDiff !== "function") return;
    setLoadingDiffHash(hash);
    const activeRepo = selectedRepoPath || panel.repo;
    try {
      const res = await fetchGitCommitDiff(
        hash,
        activeRepo ? { repoPath: activeRepo } : undefined,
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

  const handleCommitAndPush = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!commitMessage.trim() || typeof commitAndPushGitChanges !== "function") return;
    setCommitBusy(true);
    setCommitError("");
    const activeRepo = selectedRepoPath || workingTree?.repoPath || panel.repo || undefined;
    try {
      const filesToStage =
        selectedCommitFiles.size > 0 && workingTree?.files
          ? Array.from(selectedCommitFiles)
          : undefined;
      const res = await commitAndPushGitChanges({
        repoPath: activeRepo,
        message: commitMessage.trim(),
        branch: commitBranch.trim() || undefined,
        createBranch: commitCreateBranch,
        push: commitPush,
        files: filesToStage,
      });
      setCommitDrawerOpen(false);
      onNotify?.(
        t(deskOsMsgs.diffCommitSuccessToast, {
          hash: res.commitHash || "HEAD",
          branch: res.branch,
          pushed: res.pushed ? t(deskOsMsgs.diffPushedSuffix) : "",
        }),
      );
      await loadData();
    } catch (err) {
      setCommitError(err instanceof Error ? err.message : String(err));
    } finally {
      setCommitBusy(false);
    }
  };

  const handleSyncGit = async () => {
    setSyncingGit(true);
    const activeRepo = selectedRepoPath || workingTree?.repoPath || panel.repo || undefined;
    try {
      const res = await syncGitBranch({ repoPath: activeRepo, rebase: true });
      if (res.conflicted) {
        onNotify?.(t(deskOsMsgs.diffConflictBadge, { n: res.conflictFiles.length }));
      } else {
        onNotify?.(res.detail);
      }
      await loadData();
    } catch (err) {
      onNotify?.(err instanceof Error ? err.message : String(err));
    } finally {
      setSyncingGit(false);
    }
  };

  const handleRunLocalCheck = async () => {
    if (!selectedCheckId || typeof runLocalRepoCheck !== "function") return;
    setRunningCheck(true);
    const activeRepo = selectedRepoPath || workingTree?.repoPath || panel.repo || undefined;
    try {
      const res = await runLocalRepoCheck({ repoPath: activeRepo, checkId: selectedCheckId });
      setLastCheckResult(res);
      setShowCheckLogs(true);
    } catch (err) {
      onNotify?.(err instanceof Error ? err.message : String(err));
    } finally {
      setRunningCheck(false);
    }
  };

  const handleSendCheckErrorToAi = () => {
    if (!lastCheckResult || !onSendReviewToAi) return;
    const prompt = [
      `[Local Verify Failure] Script: ${lastCheckResult.label} (${lastCheckResult.checkId})`,
      `Exit code: ${lastCheckResult.exitCode} (${lastCheckResult.durationMs}ms)`,
      `Repository: ${lastCheckResult.repoPath}`,
      "",
      "```log",
      lastCheckResult.output,
      "```",
      "",
      t(deskOsMsgs.diffCheckSendAiPrompt),
    ].join("\n");
    onSendReviewToAi(prompt, 1);
    onNotify?.(t(deskOsMsgs.diffCheckSentAiToast));
  };

  const openInlineComposer = (target: ActiveDraftTarget) => {
    setDraftTarget(target);
    setDraftKind("fix");
    setDraftBody("");
  };

  const handleSaveComment = () => {
    if (!draftTarget) return;
    const created = createDiffReviewComment({
      panelId: panel.id,
      sourceRef: draftTarget.sourceRef,
      filePath: draftTarget.filePath,
      side: draftTarget.side,
      lineNo: draftTarget.lineNo,
      codeLine: draftTarget.codeLine,
      kind: draftKind,
      body: draftBody,
    });
    if (!created) return;
    persistComments((prev) => [...prev, created]);
    setDraftTarget(null);
    setDraftBody("");
    setTrayOpen(true);
  };

  const handleDeleteComment = (id: string) => {
    persistComments((prev) => prev.filter((c) => c.id !== id));
  };

  const handleReopenComment = (id: string) => {
    persistComments((prev) =>
      prev.map((c) => (c.id === id ? { ...c, status: "draft" as const } : c)),
    );
  };

  const handleClearSent = () => {
    persistComments((prev) =>
      prev.filter((c) => !(c.panelId === panel.id && c.status === "sent")),
    );
  };

  const handleSendAllDrafts = () => {
    if (draftComments.length === 0 || !onSendReviewToAi) return;
    const prompt = formatDiffReviewPrompt(draftComments, {
      jiraKey: panel.jiraKey,
      branch: panel.branch,
      title: panel.title,
    });
    if (!prompt) return;
    const count = draftComments.length;
    const sentIds = new Set(draftComments.map((c) => c.id));
    persistComments((prev) =>
      prev.map((c) => (sentIds.has(c.id) ? { ...c, status: "sent" as const } : c)),
    );
    onSendReviewToAi(prompt, count);
  };

  const renderInlineComposer = () => {
    if (!draftTarget) return null;
    return (
      <div
        className="border-y border-white/10 bg-[#0b1324] px-2.5 py-2"
        data-testid={`diff-comment-composer-${panel.id}`}
      >
        <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[10.5px] text-white/60">
          <span className="min-w-0 truncate font-mono tabular-nums">
            {`${draftTarget.filePath}${draftTarget.lineNo !== null ? `:${draftTarget.lineNo}` : ""}`}
          </span>
          <div className="inline-flex items-center gap-1 rounded bg-white/[0.04] p-0.5">
            {(["fix", "question", "suggestion"] as DiffCommentKind[]).map((k) => (
              <button
                key={k}
                type="button"
                onClick={() => setDraftKind(k)}
                className={`rounded px-2 py-0.5 text-[10px] font-medium whitespace-nowrap transition-colors ${
                  draftKind === k
                    ? "bg-white/12 text-white"
                    : "text-white/55 hover:text-white/85"
                }`}
              >
                {kindLabel(k)}
              </button>
            ))}
          </div>
        </div>
        <textarea
          value={draftBody}
          onChange={(e) => setDraftBody(e.target.value)}
          rows={2}
          maxLength={1000}
          placeholder={t(deskOsMsgs.diffCommentPh)}
          data-testid={`diff-comment-input-${panel.id}`}
          className="w-full resize-y rounded border border-white/12 bg-[#060b16] p-2 text-[11px] text-white placeholder:text-white/40 outline-none focus:border-hud-cyan/50"
        />
        <div className="mt-1.5 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={() => {
              setDraftTarget(null);
              setDraftBody("");
            }}
            className="whitespace-nowrap rounded border border-white/10 px-2.5 py-1 text-[10.5px] text-white/75 hover:bg-white/[0.06]"
          >
            {t(deskOsMsgs.diffCommentCancel)}
          </button>
          <button
            type="button"
            disabled={!draftBody.trim()}
            onClick={handleSaveComment}
            data-testid={`diff-comment-save-${panel.id}`}
            className="whitespace-nowrap rounded bg-hud-cyan/25 px-3 py-1 text-[10.5px] font-medium text-white hover:bg-hud-cyan/35 disabled:opacity-40"
          >
            {t(deskOsMsgs.diffCommentSave)}
          </button>
        </div>
      </div>
    );
  };

  const renderLineComments = (
    sourceRef: string,
    filePath: string,
    side: DiffCommentSide,
    lineNo: number | null,
  ) => {
    if (lineNo === null) return null;
    const matches = panelComments.filter(
      (c) =>
        c.sourceRef === sourceRef &&
        c.filePath === filePath &&
        c.side === side &&
        c.lineNo === lineNo,
    );
    if (matches.length === 0) return null;
    return (
      <div className="space-y-1 border-y border-white/[0.06] bg-[#0a1222] px-2.5 py-1.5 font-sans">
        {matches.map((c) => (
          <div
            key={c.id}
            className="flex items-start justify-between gap-2 text-[11px]"
            data-testid={`diff-inline-comment-${c.id}`}
          >
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5 text-[10px]">
                <span className={`font-medium ${kindTextClass(c.kind)}`}>{kindLabel(c.kind)}</span>
                {c.status === "sent" && (
                  <>
                    <span aria-hidden className="text-white/30">·</span>
                    <span className="text-[#6ee7b7]">{t(deskOsMsgs.diffSentTag)}</span>
                  </>
                )}
              </div>
              <p className="mt-0.5 whitespace-pre-wrap text-white/85">{c.body}</p>
            </div>
            <div className="flex shrink-0 items-center gap-1 text-[10px]">
              {c.status === "sent" && (
                <button
                  type="button"
                  onClick={() => handleReopenComment(c.id)}
                  className="text-white/55 hover:text-hud-cyan"
                >
                  {t(deskOsMsgs.diffReopenComment)}
                </button>
              )}
              <button
                type="button"
                onClick={() => handleDeleteComment(c.id)}
                className="text-white/45 hover:text-hud-red"
              >
                {t(deskOsMsgs.diffDeleteComment)}
              </button>
            </div>
          </div>
        ))}
      </div>
    );
  };

  const renderFileBlocks = (sourceRef: string, blocks: DiffFileBlock[]) => (
    <div className="max-h-72 overflow-auto font-mono text-[10.5px] leading-relaxed">
      {blocks.map((block) => (
        <div key={`${sourceRef}-${block.path}`} className="border-b border-white/[0.06] last:border-b-0">
          <div className="sticky top-0 z-10 flex items-center justify-between gap-2 border-b border-white/[0.06] bg-[#080e1d] px-2.5 py-1 text-[10.5px] text-hud-cyan">
            <span className="min-w-0 truncate">{block.path}</span>
            <span className="shrink-0 tabular-nums text-white/60">
              {`+${block.insertions} -${block.deletions}`}
            </span>
          </div>
          {viewMode === "unified" ? (
            <div>
              {block.lines.slice(0, 140).map((line, i) => {
                const isCommentable = line.kind === "add" || line.kind === "del" || line.kind === "context";
                const side: DiffCommentSide = line.kind === "del" ? "old" : "new";
                const lineNo = line.kind === "del" ? line.oldLineNo : (line.newLineNo ?? line.oldLineNo);
                const targetKey = `${sourceRef}:${block.path}:${side}:${lineNo ?? i}`;
                return (
                  <div key={targetKey}>
                    <div
                      className={`group flex items-start gap-1.5 px-1.5 py-px ${
                        line.kind === "add"
                          ? "bg-[#10b981]/12 text-[#a7f3d0]"
                          : line.kind === "del"
                            ? "bg-hud-red/12 text-[#fecdd3]"
                            : line.kind === "hunk" || line.kind === "meta"
                              ? "bg-white/[0.025] text-hud-cyan"
                              : "text-white/75 hover:bg-white/[0.03]"
                      }`}
                    >
                      <span className="w-7 shrink-0 select-none text-right tabular-nums text-white/30">
                        {line.oldLineNo ?? ""}
                      </span>
                      <span className="w-7 shrink-0 select-none text-right tabular-nums text-white/40">
                        {line.newLineNo ?? ""}
                      </span>
                      {isCommentable && lineNo !== null ? (
                        <button
                          type="button"
                          onClick={() =>
                            openInlineComposer({
                              sourceRef,
                              filePath: block.path,
                              side,
                              lineNo,
                              codeLine: line.text,
                              targetKey,
                            })
                          }
                          aria-label={t(deskOsMsgs.diffAddCommentAria, { line: lineNo })}
                          data-testid={`diff-add-comment-${sourceRef}-${i}`}
                          className="w-4 shrink-0 rounded text-center text-hud-cyan opacity-50 transition-opacity hover:bg-hud-cyan/20 hover:opacity-100 focus-visible:opacity-100 group-hover:opacity-100"
                        >
                          {"+"}
                        </button>
                      ) : (
                        <span className="w-4 shrink-0" />
                      )}
                      <span className="min-w-0 flex-1 whitespace-pre">{line.text}</span>
                    </div>
                    {draftTarget?.targetKey === targetKey && renderInlineComposer()}
                    {isCommentable && renderLineComments(sourceRef, block.path, side, lineNo)}
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <div className="min-w-[540px]">
                {block.splitRows.slice(0, 120).map((row, i) => {
                  if (row.kind === "hunk" || row.kind === "meta") {
                    return (
                      <div
                        key={`${sourceRef}-${block.path}-sh-${i}`}
                        className="bg-white/[0.025] px-2 py-0.5 text-hud-cyan"
                      >
                        {row.hunkText}
                      </div>
                    );
                  }
                  const leftNo = row.left?.lineNo ?? null;
                  const rightNo = row.right?.lineNo ?? null;
                  const leftKey = `${sourceRef}:${block.path}:old:${leftNo ?? i}`;
                  const rightKey = `${sourceRef}:${block.path}:new:${rightNo ?? i}`;
                  return (
                    <div key={`${sourceRef}-${block.path}-sr-${i}`}>
                      <div className="grid grid-cols-2 divide-x divide-white/[0.06]">
                        <div
                          className={`group flex items-start gap-1 px-1.5 py-px ${
                            row.left?.kind === "del" ? "bg-hud-red/12 text-[#fecdd3]" : "text-white/75"
                          }`}
                        >
                          <span className="w-6 shrink-0 select-none text-right tabular-nums text-white/30">
                            {leftNo ?? ""}
                          </span>
                          {leftNo !== null && row.left?.kind !== "empty" ? (
                            <button
                              type="button"
                              onClick={() =>
                                openInlineComposer({
                                  sourceRef,
                                  filePath: block.path,
                                  side: "old",
                                  lineNo: leftNo,
                                  codeLine: row.left?.text ?? "",
                                  targetKey: leftKey,
                                })
                              }
                              aria-label={t(deskOsMsgs.diffAddCommentAria, { line: leftNo })}
                              className="w-3.5 shrink-0 text-center text-hud-cyan opacity-35 hover:opacity-100 group-hover:opacity-100"
                            >
                              {"+"}
                            </button>
                          ) : (
                            <span className="w-3.5 shrink-0" />
                          )}
                          <span className="min-w-0 flex-1 whitespace-pre">{row.left?.text ?? ""}</span>
                        </div>
                        <div
                          className={`group flex items-start gap-1 px-1.5 py-px ${
                            row.right?.kind === "add" ? "bg-[#10b981]/12 text-[#a7f3d0]" : "text-white/75"
                          }`}
                        >
                          <span className="w-6 shrink-0 select-none text-right tabular-nums text-white/40">
                            {rightNo ?? ""}
                          </span>
                          {rightNo !== null && row.right?.kind !== "empty" ? (
                            <button
                              type="button"
                              onClick={() =>
                                openInlineComposer({
                                  sourceRef,
                                  filePath: block.path,
                                  side: "new",
                                  lineNo: rightNo,
                                  codeLine: row.right?.text ?? "",
                                  targetKey: rightKey,
                                })
                              }
                              aria-label={t(deskOsMsgs.diffAddCommentAria, { line: rightNo })}
                              className="w-3.5 shrink-0 text-center text-hud-cyan opacity-35 hover:opacity-100 group-hover:opacity-100"
                            >
                              {"+"}
                            </button>
                          ) : (
                            <span className="w-3.5 shrink-0" />
                          )}
                          <span className="min-w-0 flex-1 whitespace-pre">{row.right?.text ?? ""}</span>
                        </div>
                      </div>
                      {(draftTarget?.targetKey === leftKey || draftTarget?.targetKey === rightKey) &&
                        renderInlineComposer()}
                      {renderLineComments(sourceRef, block.path, "old", leftNo)}
                      {rightNo !== leftNo && renderLineComments(sourceRef, block.path, "new", rightNo)}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      ))}
    </div>
  );

  const hasContent =
    Boolean(linkedGate) ||
    linkedTasks.length > 0 ||
    matchedCommits.length > 0 ||
    Boolean(workingTree?.files.length) ||
    Boolean(workingTree?.remoteEnvironment);

  const effectivePanel = useMemo(
    () =>
      selectedRepoPath && selectedRepoPath !== panel.repo
        ? { ...panel, repo: selectedRepoPath }
        : panel,
    [panel, selectedRepoPath],
  );

  return (
    <div
      className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-1 py-1"
      data-testid={`desk-os-panel-diff-body-${panel.id}`}
    >
      {/* Top toolbar: repo/worktree selector · Unified/Split toggle · Refresh */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.08] pb-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2 text-[11px] text-white/60">
          {workingTree && workingTree.repos.length > 1 ? (
            <select
              value={selectedRepoPath || workingTree.repoPath || ""}
              onChange={(e) => setSelectedRepoPath(e.target.value)}
              aria-label={t(deskOsMsgs.diffRepoSelectAria)}
              data-testid={`diff-repo-select-${panel.id}`}
              className="max-w-[200px] rounded border border-white/12 bg-[#060b16] px-2 py-0.5 text-[10.5px] text-white outline-none focus:border-hud-cyan/50"
            >
              {workingTree.repos.map((r) => (
                <option key={r.path} value={r.path}>
                  {r.kind === "worktree" ? `${r.name} (${t(deskOsMsgs.diffWorktreeBadge)})` : r.name}
                </option>
              ))}
            </select>
          ) : (
            <span className="min-w-0 truncate">
              {workingTree?.repoName || panel.repo || panel.jiraKey || t(deskOsMsgs.diffCommitsHeading)}
            </span>
          )}
          {(workingTree?.branch || panel.branch) && (
            <span className="truncate font-mono text-[10.5px] text-hud-cyan">
              {`· ${workingTree?.branch || panel.branch}`}
            </span>
          )}
          {workingTree?.isWorktree && (
            <span className="font-mono text-[10px] text-[#6ee7b7]">
              {`· ${t(deskOsMsgs.diffWorktreeBadge)}`}
            </span>
          )}
          {typeof workingTree?.aheadCount === "number" && workingTree.aheadCount > 0 && (
            <span className="font-mono text-[10px] tabular-nums text-hud-cyan" aria-label={t(deskOsMsgs.diffAheadBadge, { n: workingTree.aheadCount })}>
              {t(deskOsMsgs.diffAheadBadge, { n: workingTree.aheadCount })}
            </span>
          )}
          {typeof workingTree?.behindCount === "number" && workingTree.behindCount > 0 && (
            <span className="font-mono text-[10px] tabular-nums text-hud-amber" aria-label={t(deskOsMsgs.diffBehindBadge, { n: workingTree.behindCount })}>
              {t(deskOsMsgs.diffBehindBadge, { n: workingTree.behindCount })}
            </span>
          )}
          {workingTree?.hasConflicts && (
            <span className="rounded bg-hud-red/20 px-1 font-mono text-[10px] font-semibold text-hud-red">
              {t(deskOsMsgs.diffConflictBadge, { n: workingTree.conflictFiles?.length || 1 })}
            </span>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {workingTree?.hasRemoteOrigin && (
            <button
              type="button"
              disabled={syncingGit}
              onClick={() => void handleSyncGit()}
              data-testid={`diff-sync-git-${panel.id}`}
              className="shrink-0 whitespace-nowrap rounded-md border border-white/15 bg-white/[0.06] px-2 py-1 text-[11px] text-white hover:bg-white/[0.12] disabled:opacity-45"
            >
              {syncingGit ? t(deskOsMsgs.diffSyncing) : t(deskOsMsgs.diffSyncBtn)}
            </button>
          )}
          <div className="inline-flex items-center gap-0.5 rounded-md bg-white/[0.04] p-0.5">
            <button
              type="button"
              onClick={() => setViewMode("unified")}
              data-testid={`diff-mode-unified-${panel.id}`}
              className={`whitespace-nowrap rounded px-2 py-0.5 text-[10.5px] font-medium transition-colors ${
                viewMode === "unified"
                  ? "bg-white/12 text-white"
                  : "text-white/55 hover:text-white/85"
              }`}
            >
              {t(deskOsMsgs.diffModeUnified)}
            </button>
            <button
              type="button"
              onClick={() => setViewMode("split")}
              data-testid={`diff-mode-split-${panel.id}`}
              className={`whitespace-nowrap rounded px-2 py-0.5 text-[10.5px] font-medium transition-colors ${
                viewMode === "split"
                  ? "bg-white/12 text-white"
                  : "text-white/55 hover:text-white/85"
              }`}
            >
              {t(deskOsMsgs.diffModeSplit)}
            </button>
          </div>
          <button
            type="button"
            onClick={() => setWorkbenchOpen(true)}
            data-testid={`diff-open-workbench-${panel.id}`}
            className="shrink-0 whitespace-nowrap rounded-md border border-hud-cyan/40 bg-hud-cyan/15 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-hud-cyan/25"
          >
            {t(deskOsMsgs.diffOpenWorkbench)}
          </button>
          <button
            type="button"
            onClick={() => void loadData()}
            className="shrink-0 whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-2 py-1 text-[11px] text-white/80 hover:bg-white/[0.1]"
          >
            {t(deskOsMsgs.diffRefresh)}
          </button>
        </div>
      </div>

      {/* Inline Review Comments Tray */}
      {panelComments.length > 0 ? (
        <section
          className="rounded-lg border border-white/10 bg-[#0a1222]"
          data-testid={`diff-review-tray-${panel.id}`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
            <button
              type="button"
              onClick={() => setTrayOpen((v) => !v)}
              className="flex min-w-0 items-center gap-2 text-left text-[11.5px] font-medium text-white"
            >
              <span>{t(deskOsMsgs.diffTrayTitle)}</span>
              <span className="font-mono text-[10.5px] tabular-nums text-hud-amber">
                {t(deskOsMsgs.diffTrayDraftCount, { n: draftComments.length })}
              </span>
              {sentComments.length > 0 && (
                <>
                  <span aria-hidden className="text-white/30">·</span>
                  <span className="font-mono text-[10.5px] tabular-nums text-[#6ee7b7]">
                    {t(deskOsMsgs.diffTraySentCount, { n: sentComments.length })}
                  </span>
                </>
              )}
            </button>
            <div className="flex shrink-0 items-center gap-1.5">
              {sentComments.length > 0 && (
                <button
                  type="button"
                  onClick={handleClearSent}
                  className="whitespace-nowrap rounded border border-white/10 px-2 py-1 text-[10.5px] text-white/75 hover:bg-white/[0.08]"
                >
                  {t(deskOsMsgs.diffClearSent)}
                </button>
              )}
              {draftComments.length > 0 && onSendReviewToAi && (
                <button
                  type="button"
                  onClick={handleSendAllDrafts}
                  data-testid={`diff-send-to-ai-${panel.id}`}
                  className="whitespace-nowrap rounded bg-hud-cyan/25 px-3 py-1 text-[10.5px] font-semibold text-white hover:bg-hud-cyan/35"
                >
                  {t(deskOsMsgs.diffSendToAi)}
                </button>
              )}
            </div>
          </div>
          {trayOpen && (
            <div className="divide-y divide-white/[0.06] border-t border-white/[0.08]">
              {panelComments.map((c) => (
                <div
                  key={c.id}
                  className="flex items-start justify-between gap-2 px-3 py-1.5 text-[11px]"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                      <span className={`font-medium ${kindTextClass(c.kind)}`}>{kindLabel(c.kind)}</span>
                      <span aria-hidden className="text-white/30">·</span>
                      <span className="truncate font-mono tabular-nums text-white/55">
                        {`${c.filePath}${c.lineNo !== null ? `:${c.lineNo}` : ""}`}
                      </span>
                      {c.status === "sent" && (
                        <>
                          <span aria-hidden className="text-white/30">·</span>
                          <span className="text-[#6ee7b7]">{t(deskOsMsgs.diffSentTag)}</span>
                        </>
                      )}
                    </div>
                    <p className="mt-0.5 truncate text-white/85">{c.body}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5 text-[10px]">
                    {c.status === "sent" && (
                      <button
                        type="button"
                        onClick={() => handleReopenComment(c.id)}
                        className="text-white/55 hover:text-hud-cyan"
                      >
                        {t(deskOsMsgs.diffReopenComment)}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => handleDeleteComment(c.id)}
                      className="text-white/45 hover:text-hud-red"
                    >
                      {t(deskOsMsgs.diffDeleteComment)}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      ) : (
        <p className="text-[11px] text-white/50">{t(deskOsMsgs.diffNoCommentHint)}</p>
      )}

      {loading ? (
        <div className="space-y-2 py-2" data-testid={`desk-os-panel-diff-loading-${panel.id}`}>
          <div className="h-3 w-2/3 animate-pulse rounded bg-white/[0.06]" />
          <div className="h-8 w-full animate-pulse rounded bg-white/[0.05]" />
          <div className="h-8 w-full animate-pulse rounded bg-white/[0.05]" />
          <p className="text-[11px] text-white/50">{t(deskOsMsgs.diffLoading)}</p>
        </div>
      ) : error ? (
        <div className="space-y-2 py-3 text-xs text-[#fecdd3]">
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
        <p className="py-6 text-center text-xs text-white/50">{t(deskOsMsgs.diffEmpty)}</p>
      ) : (
        <>
          {/* Linked Gate Diff Summary & Quick Approve/Reject */}
          {linkedGate && (
            <section className="space-y-2 border-b border-white/[0.08] pb-3">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-[11px] font-semibold text-hud-amber">
                    {t(deskOsMsgs.diffGateHeading)}
                  </div>
                  <p className="mt-0.5 text-xs text-white">{linkedGate.question}</p>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <button
                    type="button"
                    disabled={busyGate}
                    onClick={() => void handleGateDecision("approve")}
                    className="whitespace-nowrap rounded-md border border-[#34d399]/45 bg-[#10b981]/20 px-2.5 py-1 text-[11px] font-medium text-[#d1fae5] hover:bg-[#10b981]/30 disabled:opacity-45"
                  >
                    {t(deskOsMsgs.triageApprove)}
                  </button>
                  <button
                    type="button"
                    disabled={busyGate}
                    onClick={() => void handleGateDecision("reject")}
                    className="whitespace-nowrap rounded-md border border-hud-red/40 bg-hud-red/15 px-2.5 py-1 text-[11px] font-medium text-[#fecdd3] hover:bg-hud-red/25 disabled:opacity-45"
                  >
                    {t(deskOsMsgs.triageReject)}
                  </button>
                </div>
              </div>
              {gateFileBlocks.length > 0 && (
                <div className="overflow-hidden rounded-lg border border-white/[0.08] bg-[#060b16]">
                  {renderFileBlocks(`gate-${linkedGate.gateId}`, gateFileBlocks)}
                </div>
              )}
              {gateSummary?.files && gateSummary.files.length > 0 && (
                <div className="font-mono text-[10.5px] text-white/60">
                  {gateSummary.files.slice(0, 6).map((f) => f.path).join(" · ")}
                </div>
              )}
            </section>
          )}

          {/* Linked Task Status & Retry/Cancel */}
          {linkedTasks.length > 0 && (
            <section className="space-y-1.5 border-b border-white/[0.08] pb-3">
              <div className="text-[11px] font-semibold text-white/75">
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
                        <div className="truncate font-medium text-white">
                          {tk.title || tk.taskId}
                        </div>
                        <div className="text-[11px] text-white/60">
                          <span
                            className={
                              bucket === "failed"
                                ? "text-hud-red"
                                : bucket === "active"
                                  ? "text-hud-cyan"
                                  : bucket === "done"
                                    ? "text-[#6ee7b7]"
                                    : "text-white/60"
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
                              className="whitespace-nowrap rounded-md border border-hud-cyan/40 bg-hud-cyan/20 px-2 py-1 text-[11px] text-white hover:bg-hud-cyan/30 disabled:opacity-45"
                            >
                              {t(deskOsMsgs.triageRetry)}
                            </button>
                          )}
                          {(bucket === "active" || bucket === "queued") && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleRunTaskAction("cancel", tk)}
                              className="whitespace-nowrap rounded-md border border-hud-red/35 bg-hud-red/15 px-2 py-1 text-[11px] text-[#fecdd3] hover:bg-hud-red/25 disabled:opacity-45"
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

          {/* Working Tree Changes (Commit & Push before Create MR) */}
          {workingTree && (workingTree.remoteEnvironment && !workingTree.available ? (
            <section
              className="rounded-lg border border-hud-amber/30 bg-[#161209] px-3 py-2 text-[11px] text-hud-amber"
              data-testid={`diff-working-tree-remote-${panel.id}`}
            >
              {workingTree.reason}
            </section>
          ) : workingTree.available ? (
            <section
              className="space-y-2 border-b border-white/[0.08] pb-3"
              data-testid={`diff-working-tree-${panel.id}`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2 text-[11px]">
                  <span className="font-semibold text-white/80">
                    {t(deskOsMsgs.diffWorkingTreeHeading)}
                  </span>
                  {workingTree.files.length > 0 && (
                    <span className="font-mono text-[10.5px] tabular-nums text-white/60">
                      {`${workingTree.totalFiles} · `}
                      <span className="text-[#6ee7b7]">{`+${workingTree.insertions}`}</span>
                      {" "}
                      <span className="text-hud-red">{`-${workingTree.deletions}`}</span>
                    </span>
                  )}
                </div>
                {workingTree.files.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setCommitDrawerOpen((v) => !v)}
                    data-testid={`diff-toggle-commit-${panel.id}`}
                    className="shrink-0 whitespace-nowrap rounded-md border border-[#34d399]/40 bg-[#10b981]/15 px-2.5 py-1 text-[10.5px] font-medium text-[#d1fae5] hover:bg-[#10b981]/25"
                  >
                    {t(deskOsMsgs.diffCommitPushBtn)}
                  </button>
                )}
              </div>

              {commitDrawerOpen && workingTree.files.length > 0 && (
                <form
                  onSubmit={(e) => void handleCommitAndPush(e)}
                  data-testid={`diff-commit-form-${panel.id}`}
                  className="space-y-2 rounded-lg border border-white/10 bg-[#0a1222] p-2.5 text-[11px]"
                >
                  {commitError && (
                    <div className="rounded border border-hud-red/30 bg-hud-red/12 px-2 py-1 text-[10.5px] text-[#fecdd3]">
                      {commitError}
                    </div>
                  )}
                  <input
                    type="text"
                    value={commitMessage}
                    onChange={(e) => setCommitMessage(e.target.value)}
                    placeholder={t(deskOsMsgs.diffCommitMsgPh)}
                    required
                    data-testid={`diff-commit-msg-${panel.id}`}
                    className="w-full rounded border border-white/12 bg-[#060b16] px-2.5 py-1.5 text-[11px] text-white placeholder:text-white/35 outline-none focus:border-hud-cyan/50"
                  />
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <input
                      type="text"
                      value={commitBranch}
                      onChange={(e) => setCommitBranch(e.target.value)}
                      placeholder={t(deskOsMsgs.diffCommitBranchPh)}
                      data-testid={`diff-commit-branch-${panel.id}`}
                      className="rounded border border-white/12 bg-[#060b16] px-2.5 py-1 font-mono text-[11px] text-white placeholder:text-white/35 outline-none focus:border-hud-cyan/50"
                    />
                    <div className="flex flex-wrap items-center gap-3 text-[10.5px] text-white/75">
                      <label className="flex items-center gap-1.5">
                        <input
                          type="checkbox"
                          checked={commitCreateBranch}
                          onChange={(e) => setCommitCreateBranch(e.target.checked)}
                          className="accent-[#22d3ee]"
                        />
                        {t(deskOsMsgs.diffCommitCreateBranch)}
                      </label>
                      {workingTree.hasRemoteOrigin && (
                        <label className="flex items-center gap-1.5">
                          <input
                            type="checkbox"
                            checked={commitPush}
                            onChange={(e) => setCommitPush(e.target.checked)}
                            className="accent-[#22d3ee]"
                          />
                          {t(deskOsMsgs.diffCommitAlsoPush)}
                        </label>
                      )}
                    </div>
                  </div>

                  {/* Selective Staging Checkboxes */}
                  {workingTree.files.length > 0 && (
                    <div className="space-y-1.5 rounded border border-white/[0.07] bg-[#070d18] p-2">
                      <div className="flex items-center justify-between gap-2 text-[10.5px]">
                        <span className="font-semibold text-white/80">
                          {t(deskOsMsgs.diffStageHeading)}
                        </span>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-white/50">
                            {t(deskOsMsgs.diffStageSelectedCount, {
                              selected: selectedCommitFiles.size,
                              total: workingTree.files.length,
                            })}
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              setSelectedCommitFiles(new Set(workingTree.files.map((f) => f.path)))
                            }
                            className="text-hud-cyan hover:underline"
                          >
                            {t(deskOsMsgs.diffStageSelectAll)}
                          </button>
                          <button
                            type="button"
                            onClick={() => setSelectedCommitFiles(new Set())}
                            className="text-white/50 hover:underline"
                          >
                            {t(deskOsMsgs.diffStageClear)}
                          </button>
                        </div>
                      </div>
                      <div className="max-h-36 space-y-1 overflow-y-auto font-mono text-[10.5px]">
                        {workingTree.files.map((f) => {
                          const checked = selectedCommitFiles.has(f.path);
                          return (
                            <label
                              key={f.path}
                              className={`flex items-center justify-between gap-2 rounded px-1.5 py-0.5 transition-colors ${
                                checked ? "bg-white/[0.05] text-white" : "text-white/45"
                              }`}
                            >
                              <span className="flex min-w-0 items-center gap-1.5 truncate">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={() => {
                                    setSelectedCommitFiles((prev) => {
                                      const next = new Set(prev);
                                      if (next.has(f.path)) next.delete(f.path);
                                      else next.add(f.path);
                                      return next;
                                    });
                                  }}
                                  className="accent-[#22d3ee]"
                                />
                                <span className="font-bold text-hud-cyan">{f.status}</span>
                                <span className="truncate">{f.path}</span>
                              </span>
                              <span className="shrink-0 tabular-nums text-white/50">{`+${f.insertions} -${f.deletions}`}</span>
                            </label>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  <div className="flex items-center justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setCommitDrawerOpen(false)}
                      className="rounded border border-white/12 px-2.5 py-1 text-[10.5px] text-white/75 hover:bg-white/[0.06]"
                    >
                      {t(deskOsMsgs.diffCommentCancel)}
                    </button>
                    <button
                      type="submit"
                      disabled={commitBusy || !commitMessage.trim()}
                      data-testid={`diff-commit-submit-${panel.id}`}
                      className="rounded bg-[#10b981] px-3 py-1 text-[10.5px] font-semibold text-[#052e16] hover:opacity-90 disabled:opacity-45"
                    >
                      {commitBusy
                        ? t(deskOsMsgs.diffCommitPushing)
                        : commitPush && workingTree.hasRemoteOrigin
                          ? t(deskOsMsgs.diffCommitPushSubmit)
                          : t(deskOsMsgs.diffCommitSubmit)}
                    </button>
                  </div>
                </form>
              )}

              {/* Local Verify Check Runner */}
              {availableChecks.length > 0 && (
                <div
                  className="space-y-1.5 rounded-lg border border-white/[0.08] bg-[#070e1c] p-2.5 text-[11px]"
                  data-testid={`diff-local-checks-${panel.id}`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-white/80">
                        {t(deskOsMsgs.diffChecksHeading)}
                      </span>
                      <select
                        value={selectedCheckId}
                        onChange={(e) => setSelectedCheckId(e.target.value)}
                        className="rounded border border-white/12 bg-[#060b16] px-2 py-0.5 font-mono text-[10.5px] text-white outline-none focus:border-hud-cyan/50"
                      >
                        {availableChecks.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={runningCheck || !selectedCheckId}
                        onClick={() => void handleRunLocalCheck()}
                        data-testid={`diff-run-check-${panel.id}`}
                        className="rounded border border-hud-cyan/40 bg-hud-cyan/15 px-2.5 py-0.5 text-[10.5px] font-medium text-white hover:bg-hud-cyan/25 disabled:opacity-45"
                      >
                        {runningCheck ? t(deskOsMsgs.diffRunningCheck) : t(deskOsMsgs.diffRunCheckBtn)}
                      </button>
                    </div>
                  </div>

                  {lastCheckResult && (
                    <div className="space-y-1 rounded border border-white/[0.06] bg-[#050a14] p-2 text-[10.5px]">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span
                            className={`font-semibold ${
                              lastCheckResult.passed ? "text-[#6ee7b7]" : "text-hud-red"
                            }`}
                          >
                            {lastCheckResult.passed
                              ? t(deskOsMsgs.diffCheckPassed)
                              : t(deskOsMsgs.diffCheckFailed, { code: lastCheckResult.exitCode })}
                          </span>
                          <span className="font-mono text-white/50">
                            {t(deskOsMsgs.diffCheckDuration, { ms: lastCheckResult.durationMs })}
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          {!lastCheckResult.passed && onSendReviewToAi && (
                            <button
                              type="button"
                              onClick={handleSendCheckErrorToAi}
                              data-testid={`diff-check-send-ai-${panel.id}`}
                              className="rounded bg-hud-red/20 px-2 py-0.5 text-[10px] font-semibold text-[#fecdd3] hover:bg-hud-red/30"
                            >
                              {t(deskOsMsgs.diffCheckSendAiBtn)}
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => setShowCheckLogs((v) => !v)}
                            className="font-mono text-[10px] text-white/55 hover:text-white"
                          >
                            {showCheckLogs ? "[-]" : "[+]"}
                          </button>
                        </div>
                      </div>
                      {showCheckLogs && lastCheckResult.output && (
                        <pre className="max-h-48 overflow-y-auto whitespace-pre-wrap rounded bg-black/40 p-2 font-mono text-[10px] text-white/80">
                          {lastCheckResult.output}
                        </pre>
                      )}
                    </div>
                  )}
                </div>
              )}

              {workingTree.files.length === 0 ? (
                <p className="text-[11px] text-white/50">{t(deskOsMsgs.diffWorkingTreeClean)}</p>
              ) : workingTreeFileBlocks.length > 0 ? (
                <div className="overflow-hidden rounded-lg border border-white/[0.08] bg-[#060b16]">
                  {renderFileBlocks("working-tree", workingTreeFileBlocks)}
                </div>
              ) : (
                <div className="space-y-1 rounded-lg border border-white/[0.08] bg-[#060b16] p-2 font-mono text-[10.5px]">
                  {workingTree.files.slice(0, 12).map((f) => (
                    <div key={f.path} className="flex items-center justify-between gap-2 text-white/80">
                      <span className="truncate">{`${f.status} · ${f.path}`}</span>
                      <span className="shrink-0 tabular-nums text-white/55">{`+${f.insertions} -${f.deletions}`}</span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          ) : null)}

          {/* Matching Git Commits & Expandable Interactive Diff */}
          {matchedCommits.length > 0 && (
            <section className="space-y-1.5">
              <div className="text-[11px] font-semibold text-white/75">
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
                        className="flex w-full items-center justify-between gap-2 text-left hover:text-hud-cyan"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-xs font-medium text-white">
                            {c.subject}
                          </div>
                          <div className="font-mono text-[10.5px] tabular-nums text-white/55">
                            {`${c.shortHash} · ${c.author}`}
                          </div>
                        </div>
                        <span className="shrink-0 font-mono text-[10.5px] text-white/55">
                          {isOpen ? "−" : "+"}
                        </span>
                      </button>
                      {isOpen && (
                        <div className="mt-2 overflow-hidden rounded-lg border border-white/[0.08] bg-[#060b16]">
                          {loadingDiffHash === c.hash ? (
                            <p className="p-2 text-[11px] text-white/50">
                              {t(deskOsMsgs.diffLoading)}
                            </p>
                          ) : !cached?.patchExcerpt ? (
                            <p className="p-2 text-[11px] text-white/50">
                              {cached?.reason || t(deskOsMsgs.diffNoPatch)}
                            </p>
                          ) : (
                            renderFileBlocks(c.hash, fileBlocks)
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

      <VRReviewWorkbenchModal
        open={workbenchOpen}
        onClose={() => setWorkbenchOpen(false)}
        userKey={userKey}
        panel={effectivePanel}
        linkedGate={linkedGate}
        gatePatchExcerpt={gateSummary?.patchExcerpt}
        workingTree={workingTree}
        commits={matchedCommits}
        diffCache={diffCache}
        linkedTasks={linkedTasks}
        onSendToAi={onSendReviewToAi}
        onNotify={onNotify}
        onRefreshLocal={() => void loadData()}
      />
    </div>
  );
}
