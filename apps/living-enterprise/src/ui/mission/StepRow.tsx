/**
 * One row of the live plan. Compact by default (who, what, status, tokens, cost); the step that needs
 * attention (running, awaiting approval, failed, or selected) also shows clocks, the approval
 * decision and its latest output. Local initials disc: this folder must not depend on the shell's.
 */
import { initialsOf as initials } from "@/ui/shell/AvatarDisc";
import { AlertTriangle, RefreshCw, ShieldCheck } from "lucide-react";
import clsx from "clsx";
import { fmt, t } from "@/i18n";
import type { Mission, MissionStep, StepSnapshot, Worker } from "@/domain/types";
import { totalTokens } from "@/domain/pricing";
import { Chip } from "@/ui/common";
import { STEP_LABEL } from "@/ui/labels";
import { costUsd } from "@/ui/charts";
import { DECISION } from "@/ui/collab/messages";
import { MISSION } from "./messages";


export function InitialsDisc({ name, color, size = 28 }: { name: string; color: string; size?: number }) {
  return (
    <span aria-hidden className="inline-flex shrink-0 items-center justify-center rounded-full font-semibold text-bg" style={{ width: size, height: size, background: color, fontSize: Math.round(size * 0.38) }}>
      {initials(name)}
    </span>
  );
}

const STEP_TONE = { pending: "idle", running: "info", awaiting_approval: "warn", succeeded: "ok", failed: "err" } as const;

export function StepRow({ step, index, snap, worker, mission, selected, held, approver, onFocus }: {
  step: MissionStep; index: number; snap: StepSnapshot; worker: Worker | undefined; mission: Mission; selected: boolean; held: boolean; approver: string; onFocus: (workerId: string) => void;
}) {
  const expanded = selected || snap.status === "running" || snap.status === "awaiting_approval" || snap.status === "failed";
  const lastOutput = snap.outputs.length ? t(snap.outputs[snap.outputs.length - 1]) : null;
  const tokens = totalTokens(snap.tokens);
  const approvalTone = snap.approval?.decision === "rejected" ? "text-status-err" : snap.approval?.decision ? "text-status-ok" : "text-status-warn";
  return (
    <li>
      <button
        type="button" onClick={() => onFocus(step.workerId)} aria-pressed={selected}
        aria-label={`${index + 1}. ${t(step.name)} — ${worker?.name ?? step.workerId}, ${t(STEP_LABEL[snap.status])}`}
        className={clsx("relative flex w-full animate-rise items-start gap-2.5 rounded-xl border bg-card-solid px-2.5 py-2 text-left transition hover:bg-card-2", selected ? "border-accent/60" : "border-line-soft")}
      >
        <InitialsDisc name={worker?.name ?? "?"} color={worker?.look.accent ?? "var(--color-muted)"} size={26} />
        <span className="min-w-0 flex-1">
          <span className="flex items-center justify-between gap-2">
            <span className="text-[13px] font-medium leading-snug text-ink">{index + 1}. {t(step.name)}</span>
            <Chip tone={STEP_TONE[snap.status]} pulse={snap.status === "running" || snap.status === "awaiting_approval"} className="shrink-0 whitespace-nowrap">{t(STEP_LABEL[snap.status])}</Chip>
          </span>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[11px] text-muted">
            <span className="text-ink-2">{worker?.name}</span>
            {tokens > 0 && <span className="tabular-nums">{fmt.tokens(tokens)} {t(MISSION.tokensShort)}</span>}
            {tokens > 0 && <span className="tabular-nums">{snap.llmCostUsd > 0 ? costUsd(snap.llmCostUsd) : t(MISSION.selfHostedCost)}</span>}
            {snap.approval && !expanded && <ShieldCheck size={12} aria-hidden className={approvalTone} />}
            {snap.retries > 0 && <span className="inline-flex items-center gap-0.5 text-status-warn"><RefreshCw size={11} aria-hidden />{t(MISSION.retries, { n: snap.retries })}</span>}
          </span>
          {expanded && (
            <span className="mt-1 block space-y-0.5 text-[11px] leading-snug">
              {snap.startedAt !== undefined && <span className="block font-mono text-muted">{fmt.clock(mission.startedAt, snap.startedAt)}{snap.finishedAt !== undefined ? ` → ${fmt.clock(mission.startedAt, snap.finishedAt)}` : ""}</span>}
              {snap.approval && (
                <span className={clsx("flex items-start gap-1", approvalTone)}>
                  <ShieldCheck size={12} aria-hidden className="mt-0.5 shrink-0" />
                  {snap.approval.decision ? `${t(DECISION[snap.approval.decision])} · ${approver}` : approver ? `${t(MISSION.awaitingApproval)} · ${approver}` : t(MISSION.awaitingApproval)}
                </span>
              )}
              {snap.status === "awaiting_approval" && held && <span data-testid="step-held" className="block text-status-warn">{t(MISSION.holdHint)}</span>}
              {snap.status === "failed" && snap.error && <span className="flex items-start gap-1 text-status-err"><AlertTriangle size={12} aria-hidden className="mt-0.5 shrink-0" />{t(snap.error)}</span>}
              {lastOutput && <span className="block text-ink-2">{lastOutput}</span>}
            </span>
          )}
        </span>
      </button>
    </li>
  );
}
