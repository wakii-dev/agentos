import { useEffect, useMemo, useState } from "react";
import { t, useLocale } from "@/lib/i18n";
import type { BotTask, PendingGate } from "@/lib/companyTypes";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";
import { fetchGitCommitFeed, type GitCommitItem } from "@/lib/session";
import { deskOsMsgs } from "./deskMessages";
import {
  buildDailyStandupMarkdown,
  getTodayDateKey,
  MAX_STANDUP_NOTE_LEN,
  type StandupNotes,
} from "./vrDeskTools";

export interface VRStandupWidgetBodyProps {
  userName: string;
  companyTasks: BotTask[];
  gates: PendingGate[];
  standupNotes: StandupNotes;
  onChangeStandupNotes: (next: StandupNotes) => void;
  onNotify?: (msg: string) => void;
}

export function VRStandupWidgetBody({
  userName,
  companyTasks,
  gates,
  standupNotes,
  onChangeStandupNotes,
  onNotify,
}: VRStandupWidgetBodyProps) {
  useLocale();
  const todayKey = getTodayDateKey();
  const [commits, setCommits] = useState<GitCommitItem[]>([]);
  const [loadingCommits, setLoadingCommits] = useState(true);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let cancelled = false;
    if (typeof fetchGitCommitFeed !== "function") {
      setLoadingCommits(false);
      return undefined;
    }
    setLoadingCommits(true);
    fetchGitCommitFeed({ limit: 10 })
      .then((res) => {
        if (!cancelled) {
          setCommits(Array.isArray(res?.commits) ? res.commits : []);
        }
      })
      .catch(() => {
        if (!cancelled) setCommits([]);
      })
      .finally(() => {
        if (!cancelled) setLoadingCommits(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const doneTasks = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "done"),
    [companyTasks],
  );
  const activeTasks = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "active"),
    [companyTasks],
  );
  const failedTasks = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "failed"),
    [companyTasks],
  );

  const noteText = standupNotes.dateKey === todayKey ? standupNotes.text : "";

  const handleCopyMarkdown = async () => {
    const md = buildDailyStandupMarkdown({
      dateKey: todayKey,
      userName,
      companyTasks,
      gates,
      commits,
      standupNote: noteText,
    });
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard) {
        await navigator.clipboard.writeText(md);
      }
      setCopied(true);
      onNotify?.(t(deskOsMsgs.standupCopied));
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      /* ignore clipboard denial */
    }
  };

  return (
    <div
      className="flex min-h-0 flex-1 flex-col gap-2.5"
      data-testid="desk-os-standup-widget"
    >
      <div className="flex items-center justify-between gap-2 border-b border-white/[0.08] pb-2">
        <div className="flex items-center gap-1.5 font-mono text-[11px] tabular-nums text-slate-400">
          <span>{todayKey}</span>
          <span aria-hidden="true">{"·"}</span>
          <span>{`${doneTasks.length} ${t(deskOsMsgs.standupDoneHeading).toLowerCase()}`}</span>
          <span aria-hidden="true">{"·"}</span>
          <span>{t(deskOsMsgs.standupCommitsCount, { n: commits.length })}</span>
        </div>
        <button
          type="button"
          onClick={() => void handleCopyMarkdown()}
          data-testid="desk-os-standup-copy-btn"
          className="shrink-0 whitespace-nowrap rounded-md border border-sky-400/40 bg-sky-500/20 px-2.5 py-1 text-[11px] font-medium text-sky-50 transition-colors hover:bg-sky-500/30"
        >
          {copied ? t(deskOsMsgs.standupCopied) : t(deskOsMsgs.standupCopyMd)}
        </button>
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-2.5 overflow-y-auto sm:grid-cols-3">
        <div className="space-y-1">
          <div className="text-[11px] font-semibold text-emerald-300 tabular-nums">
            {`${t(deskOsMsgs.standupDoneHeading)} (${doneTasks.length + commits.length})`}
          </div>
          {loadingCommits ? (
            <div className="space-y-1.5 pt-1">
              <div className="h-3 w-3/4 animate-pulse rounded bg-white/[0.06]" />
              <div className="h-3 w-1/2 animate-pulse rounded bg-white/[0.06]" />
            </div>
          ) : doneTasks.length === 0 && commits.length === 0 ? (
            <p className="text-[11px] text-slate-500">{t(deskOsMsgs.standupNone)}</p>
          ) : (
            <ul className="space-y-1 text-[11px] text-slate-200">
              {doneTasks.slice(0, 3).map((tk) => (
                <li key={tk.taskId} className="truncate" title={tk.title}>
                  {tk.title || tk.taskId}
                </li>
              ))}
              {commits.slice(0, 3).map((c) => (
                <li key={c.hash} className="truncate text-slate-300" title={c.subject}>
                  <span className="mr-1 font-mono text-[10px] text-slate-400">{c.shortHash}</span>
                  {c.subject}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="space-y-1">
          <div className="text-[11px] font-semibold text-sky-300 tabular-nums">
            {`${t(deskOsMsgs.standupActiveHeading)} (${activeTasks.length})`}
          </div>
          {activeTasks.length === 0 ? (
            <p className="text-[11px] text-slate-500">{t(deskOsMsgs.standupNone)}</p>
          ) : (
            <ul className="space-y-1 text-[11px] text-slate-200">
              {activeTasks.slice(0, 5).map((tk) => (
                <li key={tk.taskId} className="truncate" title={tk.title}>
                  {tk.title || tk.taskId}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="space-y-1">
          <div className="text-[11px] font-semibold text-amber-300 tabular-nums">
            {`${t(deskOsMsgs.standupBlockersHeading)} (${gates.length + failedTasks.length})`}
          </div>
          {gates.length === 0 && failedTasks.length === 0 ? (
            <p className="text-[11px] text-slate-500">{t(deskOsMsgs.standupNone)}</p>
          ) : (
            <ul className="space-y-1 text-[11px] text-slate-200">
              {gates.slice(0, 3).map((g) => (
                <li key={g.gateId} className="truncate text-amber-200" title={g.question}>
                  {g.question}
                </li>
              ))}
              {failedTasks.slice(0, 3).map((tk) => (
                <li key={tk.taskId} className="truncate text-rose-200" title={tk.title}>
                  {tk.title || tk.taskId}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <textarea
        value={noteText}
        onChange={(e) =>
          onChangeStandupNotes({
            dateKey: todayKey,
            text: e.target.value.slice(0, MAX_STANDUP_NOTE_LEN),
          })
        }
        placeholder={t(deskOsMsgs.standupNotePh)}
        rows={2}
        data-testid="desk-os-standup-note-input"
        className="w-full resize-none rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
      />
    </div>
  );
}
