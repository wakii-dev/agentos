/** Time Travel's two questions, answered from the run's own timings. Selecting one rewinds the office to that moment. */
import { useMemo, type ReactNode } from "react";
import { Hourglass, OctagonX } from "lucide-react";
import { fmt, t } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { findBottleneck, findFailure } from "./insights";
import { INSIGHT } from "./messages";

function Card({ title, icon, onJump, testId, children }: { title: string; icon: ReactNode; onJump?: () => void; testId: string; children: ReactNode }) {
  const body = (
    <>
      <span className="flex items-center gap-1.5 text-xs font-medium text-ink">{icon}{title}</span>
      <span className="mt-0.5 block text-[11px] leading-snug text-ink-2">{children}</span>
    </>
  );
  const cls = "block w-full rounded-lg border border-line-soft px-2.5 py-1.5 text-left";
  return onJump
    ? <button type="button" data-testid={testId} onClick={onJump} className={`${cls} transition hover:bg-card-2`}>{body}</button>
    : <div data-testid={testId} className={cls}>{body}</div>;
}

export function InsightCards() {
  const mission = useStore(selectMission);
  const workers = useStore((s) => s.workers);
  const seek = useStore((s) => s.seek);
  const bottleneck = useMemo(() => findBottleneck(mission), [mission]);
  const failure = useMemo(() => findFailure(mission), [mission]);
  const stepName = (id: string) => { const s = mission.steps.find((x) => x.id === id); return s ? t(s.name) : id; };
  const workerName = (id: string) => workers.find((w) => w.id === id)?.name ?? id;
  return (
    <div className="space-y-1.5" data-testid="time-travel-insights">
      <Card title={t(INSIGHT.bottleneck)} icon={<Hourglass size={13} aria-hidden className="text-status-warn" />} onJump={bottleneck ? () => seek(bottleneck.startT) : undefined} testId="insight-bottleneck">
        {bottleneck
          ? t(INSIGHT[bottleneck.kind], { duration: fmt.duration(bottleneck.durationMs), step: stepName(bottleneck.stepId), worker: workerName(bottleneck.workerId) })
          : t(INSIGHT.noBottleneck)}
      </Card>
      <Card title={t(INSIGHT.failure)} icon={<OctagonX size={13} aria-hidden className={failure ? "text-status-err" : "text-muted"} />} onJump={failure ? () => seek(failure.at) : undefined} testId="insight-failure">
        {failure ? (
          <>
            {t(INSIGHT.failedAt, { step: stepName(failure.stepId), worker: workerName(failure.workerId) })}
            <span className="block text-ink">{t(failure.error)}</span>
            {failure.pending.length > 0 && <span className="block text-muted">{t(INSIGHT.pending, { steps: failure.pending.map((p) => stepName(p.stepId)).join(", ") })}</span>}
          </>
        ) : t(INSIGHT.noFailure)}
      </Card>
    </div>
  );
}
