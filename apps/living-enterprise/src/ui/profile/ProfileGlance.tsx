/**
 * The profile at a glance, always above the tabs: what they are on now, who with, the value they have
 * contributed, and how far they may act alone, in words. Live Mode has no per-worker run or value data, so it says that rather than
 * showing the demo script or a $0 that would read as a measurement.
 */
import { useMemo } from "react";
import { missionEconomy } from "@/domain/economics";
import type { Worker } from "@/domain/types";
import { useDiscreteSnapshot } from "@/ui/mission/useDiscreteSnapshot";
import { selectMission, useStore } from "@/engine/store";
import { COMMON, defineMessages, t } from "@/i18n";
import { Provenance } from "@/ui/common";
import { STEP_LABEL } from "@/ui/labels";
import { actorName } from "@/ui/shell/actors";
import { effectiveStepStatus } from "@/ui/shell/missionStatus";
import { supervisorOf } from "@/ui/shell/team";
import { money } from "@/ui/shell/money";
import { autonomyOf, AUTONOMY_MSG } from "./autonomy";
import { economyOf } from "./economyModel";
import { workNowOf } from "./glance";

const MAX_NAMED = 2;

const MSG = defineMessages({
  now: { vi: "Đang làm", en: "Working on" },
  with: { vi: "Làm cùng", en: "Working with" },
  value: { vi: "Giá trị đóng góp", en: "Value contributed" },
  autonomy: { vi: "Mức tự chủ", en: "Autonomy" },
  supervisor: { vi: "Người phụ trách", en: "Led by" },
  illustrative: { vi: "minh hoạ", en: "illustrative" },
  openPerson: { vi: "Mở hồ sơ {name}", en: "Open profile of {name}" },
  last: { vi: "Vừa xong: {step}", en: "Just finished: {step}" },
  next: { vi: "Sắp tới: {step}", en: "Coming up: {step}" },
  none: { vi: "Không tham gia nhiệm vụ này", en: "Not part of this mission" },
  alone: { vi: "Làm độc lập ở bước này", en: "Works alone on this step" },
  more: { vi: "+{n} người khác", en: "+{n} more" },
  inMission: { vi: "+{v} từ nhiệm vụ này", en: "+{v} from this mission" },
});

export function ProfileGlance({ worker }: { worker: Worker }) {
  const live = useStore((s) => s.mode === "live");
  const mission = useStore(selectMission);
  // Discrete slices (the snapshot object is new on every tick): events, plus who this worker's live
  // mission handoffs are with, which is all `workNowOf` reads from the links.
  const snapshot = useDiscreteSnapshot();
  useStore((s) => s.snapshot.links.filter((l) => !l.ambient && (l.from === worker.id || l.to === worker.id)).map((l) => `${l.from}>${l.to}`).join(","));
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const granted = useStore((s) => s.approvalsGranted);
  const e = useMemo(() => economyOf(worker), [worker]);
  const autonomy = autonomyOf(worker.delegationLevel);
  const select = useStore((s) => s.selectWorker);
  const supervisor = supervisorOf(worker, humans);
  const unavailable = <span className="text-muted">{t(COMMON.unavailable)}</span>;

  const now = workNowOf(mission, snapshot, worker.id);
  // A worker's own name: which of its parallel copies works with this one says nothing to the person reading (review r3-2).
  const names = [...new Set(now.partners.map((id) => workers.find((w) => w.id === id)?.baseName ?? actorName(id, workers, humans)))];
  const hidden = names.length - MAX_NAMED;
  const earned = snapshot.status === "finished" ? missionEconomy(mission, snapshot).valueByWorker[worker.id] ?? 0 : 0;

  return (
    <dl data-testid="profile-glance" className="m-0 grid grid-cols-[auto_minmax(0,1fr)] items-baseline gap-x-3 gap-y-1 border-b border-line-soft px-4 py-2.5 text-xs">
      {supervisor && (
        <>
          <dt className="whitespace-nowrap text-muted">{t(MSG.supervisor)}</dt>
          <dd data-testid="glance-supervisor" className="m-0 text-ink">
            <button
              type="button"
              data-testid="open-supervisor"
              aria-label={t(MSG.openPerson, { name: t(supervisor.role) })}
              onClick={() => select(supervisor.id)}
              className="rounded font-medium text-human underline decoration-human/40 underline-offset-2 hover:decoration-human"
            >
              {t(supervisor.role)}
            </button>
            <span className="text-muted"> · {t(MSG.illustrative)}</span>
          </dd>
        </>
      )}
      <dt className="whitespace-nowrap text-muted">{t(MSG.now)}</dt>
      <dd data-testid="glance-now" className="m-0 text-ink">
        {live ? unavailable : !now.step || !now.status ? (
          <span className="text-ink-2">{t(MSG.none)}</span>
        ) : now.when === "now" ? (
          <><span className="font-medium">{t(now.step.name)}</span> <span className="text-ink-2">· {t(STEP_LABEL[effectiveStepStatus(now.status, granted.includes(now.step.id))])}</span></>
        ) : (
          <span className="text-ink-2">{t(now.when === "last" ? MSG.last : MSG.next, { step: t(now.step.name) })}</span>
        )}
      </dd>
      <dt className="whitespace-nowrap text-muted">{t(MSG.with)}</dt>
      <dd data-testid="glance-with" className="m-0 text-ink" title={names.join(", ") || undefined}>
        {live ? unavailable : names.length === 0
          ? <span className="text-ink-2">{t(now.when === "none" ? MSG.none : MSG.alone)}</span>
          : <>{names.slice(0, MAX_NAMED).join(", ")}{hidden > 0 && <span className="text-ink-2"> {t(MSG.more, { n: hidden })}</span>}</>}
      </dd>
      <dt className="whitespace-nowrap text-muted">{t(MSG.value)}</dt>
      <dd data-testid="glance-value" className="m-0 flex flex-wrap items-center gap-x-2 gap-y-0.5">
        {live ? unavailable : (
          <>
            <span className="text-sm font-semibold tabular-nums text-status-ok">{money(e.businessValueUsd)}</span>
            <Provenance kind={e.provenance} />
            {earned > 0 && <span className="text-ink-2">{t(MSG.inMission, { v: money(earned) })}</span>}
          </>
        )}
      </dd>
      <dt className="whitespace-nowrap text-muted">{t(MSG.autonomy)}</dt>
      <dd data-testid="profile-autonomy" className="m-0 text-ink [text-wrap:pretty]">
        <span className="font-semibold">{t(autonomy.level)}</span> · {t(autonomy.label)}
        {autonomy.requiresApproval && <span className="text-status-warn"> · {t(AUTONOMY_MSG.approvalRequired)}</span>}
      </dd>
    </dl>
  );
}
