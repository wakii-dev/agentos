/** Activity: current mission · this worker's step (live) · partners · approval · outputs · error. */
import clsx from "clsx";
import { useShallow } from "zustand/react/shallow";
import { selectMission, useStore } from "@/engine/store";
import type { ActiveLink, MissionStep, StepSnapshot, Worker } from "@/domain/types";
import { fmt, t } from "@/i18n";
import { STEP_LABEL } from "@/ui/labels";
import { Chip } from "@/ui/common";
import { actorName } from "@/ui/shell/actors";
import { effectiveStepStatus } from "@/ui/shell/missionStatus";
import { RISK_LABEL } from "@/ui/timeline/messages";
import { Section } from "./Section";
import { PROFILE_MSG as MSG } from "./messages";

const STEP_TONE = { pending: "idle", running: "info", awaiting_approval: "warn", succeeded: "ok", failed: "err" } as const;

function partnersOf(links: readonly ActiveLink[], workerId: string): string[] {
  const out: string[] = [];
  for (const l of links) {
    if (l.ambient) continue; // background traffic is not a mission partner
    const other = l.from === workerId ? l.to : l.to === workerId ? l.from : null;
    if (other && !out.includes(other)) out.push(other);
  }
  return out;
}

/** The only ticking leaf: elapsed time of a running step. */
function Elapsed({ startedAt, finishedAt }: { startedAt: number; finishedAt?: number }) {
  const tMs = useStore((s) => (finishedAt === undefined ? s.tMs : finishedAt));
  return <span className="font-mono tabular-nums">{fmt.duration(Math.max(0, tMs - startedAt))}</span>;
}

function StepCard({ step, snap, startedAtIso }: { step: MissionStep; snap: StepSnapshot; startedAtIso: string }) {
  return (
    <div className={clsx("rounded-xl border p-3", snap.status === "failed" ? "border-status-err/50 bg-status-err-bg" : snap.status === "awaiting_approval" ? "border-status-warn/50 bg-status-warn-bg" : "border-line-soft bg-card-2/60")}>
      <div className="flex items-center justify-between gap-2">
        <span className="min-w-0 text-sm font-medium text-ink">{t(step.name)}</span>
        <Chip tone={STEP_TONE[snap.status]} pulse={snap.status === "running"}>{t(STEP_LABEL[snap.status])}</Chip>
      </div>
      {snap.startedAt !== undefined && (
        <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
          <dt className="text-muted">{t(MSG.startedAt)}</dt>
          <dd className="m-0 font-mono tabular-nums text-ink-2">{fmt.clock(startedAtIso, snap.startedAt)}</dd>
          <dt className="text-muted">{t(MSG.elapsed)}</dt>
          <dd className="m-0 text-ink-2"><Elapsed startedAt={snap.startedAt} finishedAt={snap.finishedAt} /></dd>
        </dl>
      )}
      {snap.retries > 0 && <p className="m-0 mt-1 text-[11px] text-status-warn">{t(MSG.retries, { n: snap.retries })}</p>}
      {snap.status === "awaiting_approval" && snap.approval && (
        <div className="mt-2 rounded-lg border border-status-warn/40 bg-status-warn-bg p-2" data-testid="approval-box">
          <div className="text-[11px] uppercase tracking-wide text-status-warn">{t(MSG.awaitingApproval)}</div>
          <div className="mt-0.5 flex items-center justify-between gap-2 text-sm text-ink">
            <span className="min-w-0">{t(snap.approval.title)}</span>
            <Chip tone={snap.approval.risk === "high" ? "err" : snap.approval.risk === "med" ? "warn" : "ok"}>{t(MSG.risk, { risk: t(RISK_LABEL[snap.approval.risk]) })}</Chip>
          </div>
        </div>
      )}
      {snap.error && snap.status === "failed" && (
        <p className="m-0 mt-2 text-sm text-status-err"><span className="font-semibold">{t(MSG.error)}: </span>{t(snap.error)}</p>
      )}
      <div className="mt-2">
        <div className="text-[11px] uppercase tracking-wide text-muted">{t(MSG.outputs)}</div>
        {snap.outputs.length === 0 ? (
          <p className="m-0 text-xs text-muted">{t(MSG.noOutputs)}</p>
        ) : (
          <ul className="m-0 mt-1 flex list-none flex-col gap-1 p-0">
            {snap.outputs.map((o, i) => <li key={i} className="text-xs leading-4 text-ink-2">• {t(o)}</li>)}
          </ul>
        )}
      </div>
    </div>
  );
}

export function ActivityTab({ worker }: { worker: Worker }) {
  const mission = useStore(selectMission);
  const steps = useStore((s) => s.snapshot.steps);
  const granted = useStore((s) => s.approvalsGranted);
  const workers = useStore((s) => s.workers);
  const partnerIds = useStore(useShallow((s) => partnersOf(s.snapshot.links, worker.id)));
  const mine = mission.steps.filter((s) => s.workerId === worker.id);
  const active = mine.find((s) => ["running", "awaiting_approval", "failed"].includes(steps[s.id]?.status ?? ""));
  const humans = useStore((s) => s.humans);
  const partners = partnerIds.map((id) => actorName(id, workers, humans));

  return (
    <div className="flex flex-col gap-5" data-testid="tab-activity">
      <Section title={t(MSG.currentMission)}>
        <p className="m-0 text-sm font-medium text-ink">{t(mission.title)}</p>
      </Section>
      <Section title={t(MSG.currentStep)}>
        {active && steps[active.id] ? (
          <StepCard step={active} snap={steps[active.id]} startedAtIso={mission.startedAt} />
        ) : (
          <p className="m-0 text-sm text-muted">{t(MSG.noStep)}</p>
        )}
      </Section>
      <Section title={t(MSG.partners)}>
        {partners.length === 0 ? (
          <p className="m-0 text-sm text-muted">{t(MSG.noPartners)}</p>
        ) : (
          <div className="flex flex-wrap gap-1.5">{partners.map((p) => <Chip key={p} tone="ai" pulse>{p}</Chip>)}</div>
        )}
      </Section>
      {mine.length > 0 && (
        <Section title={t(MSG.myStepsTitle)}>
          <ol className="m-0 flex list-none flex-col gap-1 p-0">
            {mine.map((s) => {
              const st = effectiveStepStatus(steps[s.id]?.status ?? "pending", granted.includes(s.id));
              return (
                <li key={s.id} className="flex items-center justify-between gap-2 text-sm text-ink-2">
                  <span className="min-w-0">{t(s.name)}</span>
                  <Chip tone={STEP_TONE[st]}>{t(STEP_LABEL[st])}</Chip>
                </li>
              );
            })}
          </ol>
        </Section>
      )}
    </div>
  );
}
