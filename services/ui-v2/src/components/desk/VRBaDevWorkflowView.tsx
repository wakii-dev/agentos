import { useState } from "react";
import { t, useLocale } from "@/lib/i18n";
import type { BaDevThread } from "./vrBaDevSync";
import {
  BA_DEV_ROLE_MATRIX,
  BA_DEV_SLA_RULES,
  BA_DEV_WORKFLOW_PHASES,
  deriveThreadWorkflowPhase,
  getPhaseIndex,
  type BaDevWorkflowPhaseId,
} from "./vrBaDevWorkflow";
import { baDevWfMsgs } from "./deskWidgetMessages";

export function BaDevPhaseStepper({
  thread,
  messageCount,
  busy,
  exported,
  onMarkResolved,
  onReopen,
  onExportMarkdown,
}: {
  thread: BaDevThread;
  messageCount: number;
  busy: boolean;
  exported: boolean;
  onMarkResolved: () => void;
  onReopen: () => void;
  onExportMarkdown: () => void;
}) {
  useLocale();
  const currentPhase = deriveThreadWorkflowPhase(thread, messageCount);
  const activeIdx = getPhaseIndex(currentPhase);
  const isBlocked = thread.openBlockerCount > 0;
  const isResolved = thread.status === "resolved";

  return (
    <div
      className="shrink-0 space-y-1 rounded-lg border border-white/10 bg-white/[0.025] p-1.5"
      data-testid="badev-phase-stepper"
    >
      <div className="flex items-center gap-0.5">
        {BA_DEV_WORKFLOW_PHASES.map((phase, idx) => {
          const isCurrent = phase.id === currentPhase;
          const isPassed = idx < activeIdx || isResolved;
          let cls = "border-white/10 bg-white/[0.03] text-slate-500";
          if (isCurrent) {
            cls = isBlocked && phase.id === "gate1_qa"
              ? "border-rose-400/50 bg-rose-500/20 text-rose-100"
              : phase.id === "gate2_done"
                ? "border-emerald-400/50 bg-emerald-500/20 text-emerald-100"
                : "border-sky-400/55 bg-sky-500/22 text-white";
          } else if (isPassed) {
            cls = "border-emerald-400/25 bg-emerald-500/10 text-emerald-200/90";
          }
          return (
            <div
              key={phase.id}
              title={t(baDevWfMsgs.phaseTip, { step: phase.step, title: phase.title, owner: phase.owner, sla: phase.sla })}
              className={`flex min-w-0 flex-1 items-center justify-center truncate rounded border px-1 py-0.5 text-[8.5px] font-semibold ${cls}`}
            >
              <span className="truncate">{`${phase.step}.${phase.shortLabel.split(" ")[0]}`}</span>
            </div>
          );
        })}
      </div>

      <div className="flex items-center justify-between gap-1 text-[9.5px]">
        <span className="min-w-0 truncate text-slate-400">
          {isBlocked
            ? t(baDevWfMsgs.blockedStatus, { n: thread.openBlockerCount })
            : isResolved
              ? t(baDevWfMsgs.resolvedStatus)
              : `${BA_DEV_WORKFLOW_PHASES[activeIdx]?.title ?? ""}`}
        </span>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={onExportMarkdown}
            title={t(baDevWfMsgs.exportTitle)}
            className="rounded border border-white/12 bg-white/[0.04] px-1.5 py-0.5 text-[9px] text-slate-200 hover:bg-white/10"
          >
            {t(exported ? baDevWfMsgs.exportedMd : baDevWfMsgs.exportJira)}
          </button>
          {isResolved ? (
            <button
              type="button"
              disabled={busy}
              onClick={onReopen}
              className="rounded border border-amber-400/35 bg-amber-500/15 px-1.5 py-0.5 text-[9px] font-medium text-amber-200 hover:bg-amber-500/25 disabled:opacity-50"
            >
              {t(baDevWfMsgs.reopen)}
            </button>
          ) : (
            <button
              type="button"
              disabled={busy || isBlocked}
              onClick={onMarkResolved}
              title={t(isBlocked ? baDevWfMsgs.closeGate2BlockedTitle : baDevWfMsgs.closeGate2Title)}
              className="rounded border border-emerald-400/40 bg-emerald-500/18 px-1.5 py-0.5 text-[9px] font-semibold text-emerald-100 hover:bg-emerald-500/28 disabled:opacity-40"
            >
              {t(baDevWfMsgs.closeGate2)}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export function BaDevWorkflowBlueprint({
  onStartThread,
}: {
  onStartThread?: () => void;
}) {
  useLocale();
  const [selectedPhaseId, setSelectedPhaseId] = useState<BaDevWorkflowPhaseId>("gate1_qa");
  const selected =
    BA_DEV_WORKFLOW_PHASES.find((p) => p.id === selectedPhaseId) ?? BA_DEV_WORKFLOW_PHASES[0];

  return (
    <div
      className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto pr-0.5 text-[10.5px]"
      data-testid="badev-workflow-blueprint"
    >
      {/* Interactive 5-phase pipeline */}
      <div className="space-y-1">
        <div className="flex items-center justify-between">
          <span className="font-semibold text-slate-100">{t(baDevWfMsgs.blueprintHeading)}</span>
          <span className="text-[9.5px] text-slate-400">{t(baDevWfMsgs.blueprintHint)}</span>
        </div>
        <div className="grid grid-cols-5 gap-1">
          {BA_DEV_WORKFLOW_PHASES.map((phase) => {
            const active = phase.id === selected.id;
            return (
              <button
                key={phase.id}
                type="button"
                onClick={() => setSelectedPhaseId(phase.id)}
                className={`flex flex-col items-center rounded-md border px-1 py-1 text-center transition-colors ${
                  active
                    ? phase.id === "gate1_qa"
                      ? "border-rose-400/50 bg-rose-500/18 text-white"
                      : phase.id === "gate2_done"
                        ? "border-emerald-400/50 bg-emerald-500/18 text-white"
                        : "border-sky-400/55 bg-sky-500/20 text-white"
                    : "border-white/10 bg-white/[0.03] text-slate-400 hover:bg-white/[0.07] hover:text-slate-200"
                }`}
              >
                <span className="font-mono text-[9px] font-bold">{`0${phase.step}`}</span>
                <span className="w-full truncate text-[9px] font-medium">{phase.shortLabel.split(" ")[0]}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Selected phase detail */}
      <div className="space-y-1.5 rounded-lg border border-white/12 bg-white/[0.03] p-2">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="font-semibold text-slate-100">{`${selected.step}. ${selected.title}`}</div>
            <div className="text-[9.5px] text-slate-400">{selected.goal}</div>
          </div>
          <span className="shrink-0 rounded border border-sky-400/30 bg-sky-500/15 px-1.5 py-0.5 font-mono text-[9px] text-sky-200">
            {selected.owner}
          </span>
        </div>
        <div className="flex items-center justify-between border-y border-white/8 py-1 text-[9.5px]">
          <span className="font-mono text-slate-200">{t(baDevWfMsgs.slaLabel, { sla: selected.sla })}</span>
          <span className="truncate pl-2 text-emerald-300">{t(baDevWfMsgs.exitLabel, { exit: selected.exitGate })}</span>
        </div>
        <ul className="space-y-0.5 text-[10px] text-slate-300">
          {selected.checklist.map((item) => (
            <li key={item} className="flex items-start gap-1.5">
              <span className="mt-[2px] text-emerald-400">{"✓"}</span>
              <span>{item}</span>
            </li>
          ))}
        </ul>
      </div>

      {/* SLA & Escalation Rules */}
      <div className="space-y-1">
        <div className="font-semibold text-slate-200">{t(baDevWfMsgs.slaRulesHeading)}</div>
        <div className="space-y-1">
          {BA_DEV_SLA_RULES.map((rule) => {
            const borderCls =
              rule.tone === "rose"
                ? "border-rose-400/30 bg-rose-500/8"
                : rule.tone === "amber"
                  ? "border-amber-400/30 bg-amber-500/8"
                  : "border-emerald-400/30 bg-emerald-500/8";
            const badgeCls =
              rule.tone === "rose"
                ? "text-rose-200"
                : rule.tone === "amber"
                  ? "text-amber-200"
                  : "text-emerald-200";
            return (
              <div key={rule.type} className={`rounded-md border px-2 py-1 ${borderCls}`}>
                <div className="flex items-center justify-between text-[9.5px]">
                  <span className={`font-semibold ${badgeCls}`}>{rule.type}</span>
                  <span className="font-mono text-slate-300">{rule.target}</span>
                </div>
                <div className="text-[9.5px] text-slate-400">{rule.action}</div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Role Responsibility Matrix */}
      <div className="space-y-1">
        <div className="font-semibold text-slate-200">{t(baDevWfMsgs.roleMatrixHeading)}</div>
        <div className="grid grid-cols-1 gap-1">
          {BA_DEV_ROLE_MATRIX.map((r) => (
            <div key={r.role} className="flex items-start gap-2 rounded-md border border-white/8 bg-white/[0.02] px-2 py-1">
              <span className="mt-0.5 shrink-0 rounded border border-white/15 bg-white/[0.06] px-1 font-mono text-[8.5px] font-bold uppercase text-sky-200">
                {r.role}
              </span>
              <div className="min-w-0 text-[9.5px] text-slate-400">
                <span className="font-semibold text-slate-200">{`${r.title}: `}</span>
                {r.duties}
              </div>
            </div>
          ))}
        </div>
      </div>

      {onStartThread && (
        <button
          type="button"
          onClick={onStartThread}
          className="mt-auto shrink-0 rounded-lg border border-sky-400/45 bg-sky-500/22 py-1.5 text-[10.5px] font-semibold text-white hover:bg-sky-500/32"
        >
          {t(baDevWfMsgs.startThreadCta)}
        </button>
      )}
    </div>
  );
}
