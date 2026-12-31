import { useCallback, useEffect, useMemo, useState } from "react";
import { t, useLocale } from "@/lib/i18n";
import type { BotBubble } from "@/lib/companyTypes";
import { parseUnifiedDiff } from "@/lib/gitDiff";
import {
  fetchGitCommitDiff,
  fetchGitCommitFeed,
  type GitCommitDiff,
  type GitCommitFeed,
  type GitCommitItem,
} from "@/lib/session";
import { deskOsMsgs } from "./deskMessages";

const POLL_INTERVAL_MS = 20_000;
const SUBJECT_JIRA_KEY_RE = /\b([A-Z][A-Z0-9]{1,11}-\d{1,6})\b/g;
const REF_JIRA_KEY_RE = /(?:^|[\s/([_])([A-Za-z]{2,12}-\d{1,6})(?=$|[^A-Za-z0-9])/g;
const NON_JIRA_PREFIXES = new Set(["UTF", "SHA", "ISO", "HTTP", "TLS", "AES", "RSA", "RFC", "CVE", "PR"]);

export function extractJiraKeysFromCommit(
  commit: Pick<GitCommitItem, "subject" | "refs">,
): string[] {
  const found = new Set<string>();
  const addKey = (raw: string) => {
    const upper = raw.toUpperCase();
    const prefix = upper.split("-")[0] ?? "";
    if (!prefix || NON_JIRA_PREFIXES.has(prefix)) return;
    found.add(upper);
  };

  for (const m of commit.subject.matchAll(SUBJECT_JIRA_KEY_RE)) {
    if (m[1]) addKey(m[1]);
  }
  for (const ref of commit.refs ?? []) {
    for (const m of ref.matchAll(REF_JIRA_KEY_RE)) {
      if (m[1]) addKey(m[1]);
    }
  }
  return Array.from(found);
}

export interface VRGitCommitFeedWidgetBodyProps {
  bots: BotBubble[];
  limit?: number;
  onSelectBot?: (bot: BotBubble) => void;
  onOpenJiraKey?: (jiraKey: string, commit: GitCommitItem) => void;
}

export function VRGitCommitFeedWidgetBody({
  bots,
  limit = 15,
  onSelectBot,
  onOpenJiraKey,
}: VRGitCommitFeedWidgetBodyProps) {
  useLocale();
  const [feed, setFeed] = useState<GitCommitFeed | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [selectedRepoPath, setSelectedRepoPath] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [expandedHash, setExpandedHash] = useState<string | null>(null);
  const [diffCache, setDiffCache] = useState<Record<string, GitCommitDiff>>({});
  const [diffLoadingHash, setDiffLoadingHash] = useState<string | null>(null);
  const [copiedHash, setCopiedHash] = useState<string | null>(null);

  const loadFeed = useCallback(
    async (opts?: { silent?: boolean; repoPath?: string }) => {
      if (typeof fetchGitCommitFeed !== "function") {
        setLoading(false);
        return;
      }
      const targetRepo = opts?.repoPath ?? selectedRepoPath;
      if (opts?.silent) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError("");
      try {
        const res = await fetchGitCommitFeed({
          ...(targetRepo ? { repoPath: targetRepo } : {}),
          limit,
        });
        setFeed(res);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [limit, selectedRepoPath],
  );

  useEffect(() => {
    void loadFeed();
  }, [loadFeed]);

  useEffect(() => {
    const iv = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void loadFeed({ silent: true });
    }, POLL_INTERVAL_MS);
    return () => window.clearInterval(iv);
  }, [loadFeed]);

  const activeBotsForRepo = useMemo(() => {
    if (!feed?.repoName) return bots.filter((b) => b.status === "working");
    const repoLower = feed.repoName.toLowerCase();
    return bots.filter((b) => {
      const botRepo = (b.repo || "").toLowerCase();
      return b.status === "working" && (!botRepo || botRepo.includes(repoLower) || repoLower.includes(botRepo));
    });
  }, [bots, feed?.repoName]);

  const filteredCommits = useMemo(() => {
    const list = feed?.commits ?? [];
    const q = searchQuery.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (c) =>
        c.subject.toLowerCase().includes(q) ||
        c.author.toLowerCase().includes(q) ||
        c.shortHash.toLowerCase().includes(q) ||
        c.refs.some((r) => r.toLowerCase().includes(q)),
    );
  }, [feed?.commits, searchQuery]);

  const handleToggleCommit = async (hash: string) => {
    if (expandedHash === hash) {
      setExpandedHash(null);
      return;
    }
    setExpandedHash(hash);
    if (diffCache[hash] || typeof fetchGitCommitDiff !== "function") return;
    setDiffLoadingHash(hash);
    try {
      const res = await fetchGitCommitDiff(hash, selectedRepoPath ? { repoPath: selectedRepoPath } : undefined);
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
      setDiffLoadingHash((cur) => (cur === hash ? null : cur));
    }
  };

  const handleCopyHash = async (hash: string) => {
    if (typeof navigator === "undefined" || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(hash);
      setCopiedHash(hash);
      window.setTimeout(() => setCopiedHash((cur) => (cur === hash ? null : cur)), 1500);
    } catch {
      // ignore clipboard errors gracefully
    }
  };

  const handleChangeRepo = (repoPath: string) => {
    setSelectedRepoPath(repoPath);
    setExpandedHash(null);
    setDiffCache({});
  };

  return (
    <div
      className="flex min-h-0 flex-1 flex-col gap-2"
      data-testid="desk-os-git-commit-feed"
    >
      {/* Top Status & Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-[11px]">
          {feed?.available && (
            <>
              <span
                className="rounded border border-sky-400/30 bg-sky-500/12 px-1.5 py-0.5 font-mono text-[10px] text-sky-200"
                data-testid="git-feed-branch"
              >
                {feed.branch}
              </span>
              {feed.dirtyCount > 0 ? (
                <span className="rounded border border-amber-400/30 bg-amber-500/12 px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-amber-200">
                  {t(deskOsMsgs.gitDirtyCount, { n: feed.dirtyCount })}
                </span>
              ) : (
                <span className="rounded border border-emerald-400/25 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] text-emerald-200">
                  {t(deskOsMsgs.gitCleanTree)}
                </span>
              )}
            </>
          )}

          {activeBotsForRepo.length > 0 && (
            <button
              type="button"
              onClick={() => onSelectBot?.(activeBotsForRepo[0])}
              data-testid="git-feed-active-bots"
              className="inline-flex items-center gap-1 rounded border border-emerald-400/30 bg-emerald-500/12 px-1.5 py-0.5 text-[10px] text-emerald-200 hover:bg-emerald-500/22"
            >
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
              <span>{t(deskOsMsgs.gitActiveBots, { n: activeBotsForRepo.length })}</span>
            </button>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {feed && feed.repos.length > 1 && (
            <select
              value={selectedRepoPath || feed.repoPath}
              onChange={(e) => handleChangeRepo(e.target.value)}
              aria-label={t(deskOsMsgs.gitRepoAria)}
              data-testid="git-feed-repo-select"
              className="max-w-[140px] truncate rounded-md border border-white/12 bg-black/35 px-1.5 py-0.5 font-mono text-[10.5px] text-slate-200 outline-none focus:border-sky-400/50"
            >
              {feed.repos.map((r) => (
                <option key={r.path} value={r.path} className="bg-[#0b1222]">
                  {r.name}
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            title={t(deskOsMsgs.gitRefresh)}
            data-testid="git-feed-refresh"
            disabled={loading || refreshing}
            onClick={() => void loadFeed({ silent: true })}
            className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-[11px] text-slate-300 hover:bg-white/10 hover:text-white disabled:opacity-45"
          >
            <span className={refreshing ? "inline-block animate-spin" : ""}>{"↻"}</span>
          </button>
        </div>
      </div>

      {/* Filter Input */}
      <input
        value={searchQuery}
        onChange={(e) => setSearchQuery(e.target.value)}
        placeholder={t(deskOsMsgs.gitSearchPh)}
        data-testid="git-feed-search"
        className="w-full rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/50"
      />

      {/* Feed Body */}
      <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto pr-0.5">
        {loading ? (
          <div className="space-y-2 py-2" data-testid="git-feed-loading">
            <div className="h-10 animate-pulse rounded-lg bg-white/[0.05]" />
            <div className="h-10 animate-pulse rounded-lg bg-white/[0.04]" />
            <div className="h-10 animate-pulse rounded-lg bg-white/[0.03]" />
          </div>
        ) : error ? (
          <div
            className="rounded-lg border border-rose-400/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
            data-testid="git-feed-error"
          >
            {error}
          </div>
        ) : !feed?.available ? (
          <div
            className="rounded-lg border border-white/10 bg-white/[0.02] px-3 py-4 text-center text-xs text-slate-400"
            data-testid="git-feed-unavailable"
          >
            {feed?.reason || t(deskOsMsgs.gitUnavailable)}
          </div>
        ) : filteredCommits.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-500" data-testid="git-feed-empty">
            {t(searchQuery.trim() ? deskOsMsgs.gitNoMatches : deskOsMsgs.gitNoCommits)}
          </div>
        ) : (
          filteredCommits.map((commit) => {
            const isExpanded = expandedHash === commit.hash;
            const cachedDiff = diffCache[commit.hash];
            const isDiffLoading = diffLoadingHash === commit.hash;
            const diffBlocks = cachedDiff?.available ? parseUnifiedDiff(cachedDiff.patchExcerpt) : [];
            const jiraKeys = extractJiraKeysFromCommit(commit);

            return (
              <div
                key={commit.hash}
                className={`overflow-hidden rounded-xl border transition-colors ${
                  isExpanded
                    ? "border-sky-400/35 bg-white/[0.06]"
                    : "border-white/[0.07] bg-white/[0.03] hover:bg-white/[0.06]"
                }`}
                data-testid={`git-commit-row-${commit.shortHash}`}
              >
                <div
                  role="button"
                  tabIndex={0}
                  onClick={() => void handleToggleCommit(commit.hash)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      void handleToggleCommit(commit.hash);
                    }
                  }}
                  className="flex w-full cursor-pointer items-start gap-2 px-2.5 py-2 text-left"
                >
                  <span
                    className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-white/12 bg-slate-800/90 font-mono text-[9.5px] font-semibold text-sky-200"
                    title={commit.author}
                  >
                    {commit.authorInitials}
                  </span>

                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="line-clamp-1 text-xs font-medium text-slate-100">
                        {commit.subject}
                      </span>
                      {jiraKeys.map((jiraKey) => (
                        <button
                          key={jiraKey}
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onOpenJiraKey?.(jiraKey, commit);
                          }}
                          title={t(deskOsMsgs.gitOpenJiraTitle, { key: jiraKey })}
                          data-testid={`git-commit-jira-${commit.shortHash}-${jiraKey}`}
                          className="rounded border border-amber-400/45 bg-amber-500/18 px-1.5 py-0.2 font-mono text-[9px] font-semibold text-amber-200 transition-colors hover:bg-amber-500/32 hover:text-white"
                        >
                          {jiraKey}
                        </button>
                      ))}
                      {commit.refs.map((ref) => (
                        <span
                          key={ref}
                          className="rounded border border-violet-400/30 bg-violet-500/15 px-1 py-0.2 font-mono text-[9px] text-violet-200"
                        >
                          {ref}
                        </span>
                      ))}
                    </div>

                    <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10px] text-slate-400">
                      <span className="font-mono text-sky-300">{commit.shortHash}</span>
                      <span className="truncate">{commit.author}</span>
                      <span>{commit.relativeTime}</span>
                      {commit.filesChanged > 0 && (
                        <span className="font-mono tabular-nums text-slate-400">
                          {t(deskOsMsgs.gitFilesStat, { n: commit.filesChanged })}
                        </span>
                      )}
                      {(commit.insertions > 0 || commit.deletions > 0) && (
                        <span className="flex items-center gap-1 font-mono tabular-nums">
                          {commit.insertions > 0 && (
                            <span className="text-emerald-300">{`+${commit.insertions}`}</span>
                          )}
                          {commit.deletions > 0 && (
                            <span className="text-rose-300">{`-${commit.deletions}`}</span>
                          )}
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                {isExpanded && (
                  <div
                    className="border-t border-white/[0.08] bg-[#050912]"
                    data-testid={`git-commit-diff-${commit.shortHash}`}
                  >
                    <div className="flex items-center justify-between gap-2 border-b border-white/[0.06] bg-white/[0.02] px-2.5 py-1 text-[10px]">
                      <span className="truncate font-mono text-slate-400">{commit.hash}</span>
                      <button
                        type="button"
                        onClick={() => void handleCopyHash(commit.hash)}
                        className="shrink-0 rounded border border-white/10 bg-white/[0.04] px-1.5 py-0.5 text-[10px] text-slate-300 hover:bg-white/10 hover:text-white"
                      >
                        {t(copiedHash === commit.hash ? deskOsMsgs.gitCopied : deskOsMsgs.gitCopyHash)}
                      </button>
                    </div>

                    {isDiffLoading ? (
                      <div className="px-3 py-2 text-[11px] text-slate-400">
                        {t(deskOsMsgs.gitDiffLoading)}
                      </div>
                    ) : !cachedDiff?.available ? (
                      <div className="px-3 py-2 text-[11px] text-slate-400">
                        {cachedDiff?.reason || t(deskOsMsgs.gitDiffEmpty)}
                      </div>
                    ) : diffBlocks.length === 0 ? (
                      <div className="px-3 py-2 text-[11px] text-slate-400">
                        {t(deskOsMsgs.gitDiffEmpty)}
                      </div>
                    ) : (
                      <div className="max-h-56 overflow-auto font-mono text-[10px] leading-4">
                        {diffBlocks.map((block, bIdx) => (
                          <div key={`${block.path}-${bIdx}`} className="border-b border-white/[0.06] last:border-b-0">
                            <div className="sticky top-0 flex items-center justify-between bg-[#0a1324] px-2.5 py-1 text-[10px]">
                              <span className="truncate font-semibold text-slate-200">{block.path}</span>
                              <span className="ml-2 shrink-0 space-x-1.5 tabular-nums">
                                <span className="text-emerald-300">{`+${block.insertions}`}</span>
                                <span className="text-rose-300">{`-${block.deletions}`}</span>
                              </span>
                            </div>
                            {block.lines.map((line, lIdx) => {
                              const cls =
                                line.kind === "add"
                                  ? "bg-emerald-500/12 text-emerald-100"
                                  : line.kind === "del"
                                    ? "bg-rose-500/12 text-rose-100"
                                    : line.kind === "hunk"
                                      ? "bg-sky-500/10 text-sky-300"
                                      : "text-slate-400";
                              const prefix = line.kind === "add" ? "+" : line.kind === "del" ? "-" : " ";
                              return (
                                <div key={lIdx} className={`whitespace-pre px-2.5 ${cls}`}>
                                  {line.kind === "hunk" || line.kind === "meta"
                                    ? line.text
                                    : `${prefix}${line.text}`}
                                </div>
                              );
                            })}
                          </div>
                        ))}
                        {cachedDiff.truncated && (
                          <div className="px-2.5 py-1 text-[10px] text-amber-200/90">
                            {t(deskOsMsgs.gitDiffTruncated)}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
