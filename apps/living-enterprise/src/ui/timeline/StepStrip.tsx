/**
 * One chip per mission step, scrolling horizontally with edge fades. The running step is the most
 * prominent thing in the strip: solid status colour, glow, avatar, full worker name + status, kept in
 * view. The others stay to the step name (the worker is in their title and accessible name), which
 * leaves room for long worker names. Finished steps recede to an outline with a green check. The chip
 * itself never pulses (its opacity would dip below the finished chips around it); only the small dot does.
 */
import { useEffect, useMemo } from "react";
import clsx from "clsx";
import { Check, Hourglass, OctagonX, RotateCw, ShieldCheck } from "lucide-react";
import { selectMission, useStore } from "@/engine/store";
import type { MissionStep, StepStatus, Worker } from "@/domain/types";
import { fmt, t, useLocale } from "@/i18n";
import { STEP_LABEL } from "@/ui/labels";
import { AvatarDisc } from "@/ui/shell/AvatarDisc";
import { effectiveStepStatus } from "@/ui/shell/missionStatus";
import { useScrollFade } from "@/ui/shell/useScrollFade";
import { timelineMarks } from "./marks";
import { TIMELINE_MSG as MSG } from "./messages";

const STEP_CLASS: Record<StepStatus, string> = {
  pending: "border-line-soft text-ink-2/80",
  running: "border-transparent bg-status-info font-semibold text-bg shadow-[0_0_14px_var(--color-status-info)]",
  awaiting_approval: "border-transparent bg-status-warn font-semibold text-bg shadow-[0_0_14px_var(--color-status-warn)]",
  succeeded: "border-line-soft text-ink-2",
  failed: "border-transparent bg-status-err font-semibold text-bg",
};

const isActive = (status: StepStatus) => status === "running" || status === "awaiting_approval";

/** Row width at the narrowest supported viewport (1280), and the room the running chip takes in it. */
const STRIP_W = 1232;
const ACTIVE_CHIP_W = 270;
const CHIP_GAP = 6;
const CHIP_MIN_W = 100;

/**
 * Widest a resting chip may be so that every step fits on one row at 1280: long names wrap to a second
 * line only when the mission has enough steps to need it.
 */
export function chipMaxWidth(stepCount: number): number {
  if (stepCount <= 1) return STRIP_W;
  const rest = stepCount - 1;
  return Math.max(CHIP_MIN_W, Math.floor((STRIP_W - ACTIVE_CHIP_W - CHIP_GAP * rest) / rest));
}

function StepChip({ step, index, status, worker, selected, next, maxWidth, bottleneckMs, retries, onFocus }: {
  step: MissionStep; index: number; status: StepStatus; worker: Worker | undefined; selected: boolean; next: boolean; maxWidth: number;
  /** Set once this step has run and it was the run's longest delay; not announced before it happens. */
  bottleneckMs: number | null;
  retries: number;
  onFocus: () => void;
}) {
  const workerName = worker?.name ?? step.workerId;
  const stepName = t(step.name);
  const notes = [
    bottleneckMs !== null ? t(MSG.bottleneck, { duration: fmt.duration(bottleneckMs) }) : "",
    status === "failed" ? t(MSG.failed) : retries > 0 ? t(MSG.recovered, { n: retries }) : "",
  ].filter(Boolean);
  const aria = [t(MSG.stepAria, { n: index + 1, step: stepName, worker: workerName, status: t(STEP_LABEL[status]) }), ...notes].join(" · ");
  const active = isActive(status);
  return (
    <li className="shrink-0">
      <button
        type="button"
        onClick={onFocus}
        aria-label={aria}
        title={aria}
        data-step-id={step.id}
        data-step-status={status}
        data-current={active ? "true" : undefined}
        data-next={next ? "true" : undefined}
        data-bottleneck={bottleneckMs !== null ? "true" : undefined}
        data-recovered={retries > 0 && status !== "failed" ? "true" : undefined}
        style={active ? undefined : { maxWidth }}
        className={clsx(
          "flex h-8 items-center gap-1.5 rounded-lg border px-2 text-left",
          active && "whitespace-nowrap pl-1",
          STEP_CLASS[status],
          next && "border-status-info/60 text-ink",
          selected && (active ? "ring-2 ring-ink" : "ring-1 ring-accent"),
        )}
      >
        {active && worker && <AvatarDisc name={worker.name} kind={worker.kind} look={worker.look} size="xs" glow={false} />}
        <span>
          <span className={clsx("block text-[11px]", active ? "leading-[14px]" : "leading-[13px] [text-wrap:balance]")}>{stepName}</span>
          {active && <span className="block text-[10px] font-medium leading-3">{workerName} · {t(STEP_LABEL[status])}</span>}
        </span>
        {status === "running" && <span aria-hidden className="h-1.5 w-1.5 shrink-0 rounded-full bg-bg animate-pulse-soft" />}
        {status === "succeeded" && <Check aria-hidden className="h-3.5 w-3.5 shrink-0 text-status-ok" />}
        {status === "failed" && <OctagonX aria-hidden className="h-3.5 w-3.5 shrink-0" />}
        {retries > 0 && status !== "failed" && <RotateCw aria-hidden className={clsx("h-3 w-3 shrink-0", active ? "text-bg" : "text-status-err")} />}
        {bottleneckMs !== null && <Hourglass aria-hidden className={clsx("h-3 w-3 shrink-0", active ? "text-bg" : "text-status-warn")} />}
        {step.requiresApproval && <ShieldCheck aria-hidden className={clsx("h-3.5 w-3.5 shrink-0", status === "awaiting_approval" ? "text-bg" : "text-muted")} />}
      </button>
    </li>
  );
}

export function StepStrip() {
  useLocale();
  const mission = useStore(selectMission);
  const workers = useStore((s) => s.workers);
  const steps = useStore((s) => s.snapshot.steps);
  const granted = useStore((s) => s.approvalsGranted);
  const selectedWorkerId = useStore((s) => s.selectedWorkerId);
  const reduced = useStore((s) => s.reducedMotion);
  const snapshotRunning = useStore((s) => s.snapshot.status === "running");
  const focusWorker = useStore((s) => s.focusWorker);
  const byId = useMemo(() => new Map(workers.map((w) => [w.id, w] as const)), [workers]);
  const { ref, style } = useScrollFade<HTMLDivElement>("x");
  const bottleneck = useMemo(() => timelineMarks(mission).bottleneck, [mission]);
  const statusOf = (id: string): StepStatus => effectiveStepStatus(steps[id]?.status ?? "pending", granted.includes(id));
  const activeStepId = mission.steps.find((s) => isActive(statusOf(s.id)))?.id ?? null;
  // Between two steps nothing is running: the one about to start carries the eye until it does.
  const nextStepId = activeStepId ? null : mission.steps.find((s) => statusOf(s.id) === "pending")?.id ?? null;

  // Keep the running chip in view. Scrolls this strip only: scrollIntoView could also move the page.
  useEffect(() => {
    const strip = ref.current;
    if (!strip || !activeStepId) return;
    const chip = Array.from(strip.querySelectorAll<HTMLElement>("[data-step-id]")).find((el) => el.dataset.stepId === activeStepId);
    if (!chip) return;
    strip.scrollTo?.({ left: chip.offsetLeft - (strip.clientWidth - chip.offsetWidth) / 2, behavior: reduced ? "auto" : "smooth" });
  }, [activeStepId, reduced, ref]);

  return (
    <div ref={ref} style={style} className="min-w-0 flex-1 overflow-x-auto [scrollbar-width:none]" data-testid="step-strip-scroller">
      <ol aria-label={t(MSG.steps)} data-testid="step-strip" className="relative m-0 flex w-max list-none items-center gap-1.5 p-0">
        {mission.steps.map((step, i) => (
          <StepChip
            key={step.id}
            step={step}
            index={i}
            status={statusOf(step.id)}
            bottleneckMs={bottleneck?.stepId === step.id && statusOf(step.id) !== "pending" ? bottleneck.durationMs : null}
            retries={steps[step.id]?.retries ?? 0}
            worker={byId.get(step.workerId)}
            selected={selectedWorkerId === step.workerId}
            next={step.id === nextStepId && snapshotRunning}
            maxWidth={chipMaxWidth(mission.steps.length)}
            onFocus={() => focusWorker(step.workerId)}
          />
        ))}
      </ol>
    </div>
  );
}
