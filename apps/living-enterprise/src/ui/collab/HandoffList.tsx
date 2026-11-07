/** "Người và nhân viên số": who handed work to whom, and which people decide, as the mission runs. Selecting a row rewinds there. */
import { ArrowRight, ShieldCheck } from "lucide-react";
import { useMemo } from "react";
import { fmt, t } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { Disclosure } from "@/ui/charts";
import { ActorName } from "./HumanTag";
import { COLLAB, PEOPLE } from "./messages";
import { MissionTeams } from "./MissionTeams";
import { approverOf, handoffPairs, missionTeams, resolveActor } from "./people";

export function HandoffList() {
  const mission = useStore(selectMission);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const passed = useStore((s) => s.snapshot.passed);
  const steps = useStore((s) => s.snapshot.steps);
  const seek = useStore((s) => s.seek);
  const pairs = useMemo(() => handoffPairs(passed), [passed]);
  const decisions = mission.steps.filter((s) => steps[s.id]?.approval);
  const teams = useMemo(() => missionTeams(mission, workers, humans), [mission, workers, humans]);
  const staffed = teams.reduce((a, x) => a + x.workers.length, 0);
  const meta = teams.length > 0
    ? t(PEOPLE.teamsMeta, { people: fmt.int(teams.filter((x) => x.person).length), workers: fmt.int(staffed) })
    : fmt.int(pairs.length + decisions.length);
  const small = "mb-1 text-[11px] uppercase tracking-wide text-muted";
  const row = "flex w-full flex-wrap items-center gap-1 rounded-lg px-1.5 py-1 text-left text-[11px] text-ink-2 hover:bg-card-2";
  return (
    <Disclosure title={t(PEOPLE.title)} meta={meta} testId="collab-people">
      {teams.length > 0 && (
        <section className="mb-2">
          <h4 className={small}>{t(PEOPLE.teamsTitle)}</h4>
          <MissionTeams teams={teams} />
        </section>
      )}
      {teams.length > 0 && <h4 className={small}>{t(PEOPLE.flowsTitle)}</h4>}
      {pairs.length + decisions.length === 0 ? <p className="text-[11px] text-muted">{t(PEOPLE.none)}</p> : (
        <ul className="space-y-0.5" data-testid="collab-handoffs">
          {pairs.map((p) => (
            <li key={`${p.from}-${p.to}`}>
              <button type="button" className={row} onClick={() => seek(p.lastT)} aria-label={t(COLLAB.handoffFlow)}>
                <ActorName actor={resolveActor(p.from, workers, humans)} />
                <ArrowRight size={12} aria-hidden className="shrink-0 text-muted" />
                <ActorName actor={resolveActor(p.to, workers, humans)} />
                {p.count > 1 && <span className="tabular-nums text-muted">×{fmt.int(p.count)}</span>}
              </button>
            </li>
          ))}
          {decisions.map((s) => {
            const approval = steps[s.id].approval;
            const who = approval && approverOf(approval, workers, humans);
            if (!approval || !who) return null;
            return (
              <li key={s.id}>
                <button type="button" className={row} onClick={() => seek(approval.decidedAt ?? approval.requestedAt)} aria-label={t(PEOPLE.decides, { step: t(s.name) })}>
                  <ShieldCheck size={12} aria-hidden className="shrink-0 text-status-ok" />
                  <ActorName actor={who} />
                  <span>{t(PEOPLE.decides, { step: t(s.name) })}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </Disclosure>
  );
}
