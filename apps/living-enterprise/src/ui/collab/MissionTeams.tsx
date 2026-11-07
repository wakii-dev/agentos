/** One person leads many digital workers: who on this mission reports to whom. A name focuses that worker in the office. */
import { fmt, t } from "@/i18n";
import { useStore } from "@/engine/store";
import { ActorName } from "./HumanTag";
import { PEOPLE } from "./messages";
import type { MissionTeam } from "./people";

export function MissionTeams({ teams }: { teams: readonly MissionTeam[] }) {
  const focusWorker = useStore((s) => s.focusWorker);
  return (
    <ul className="space-y-1" data-testid="collab-teams" aria-label={t(PEOPLE.teamsTitle)}>
      {teams.map((team) => (
        <li key={team.person?.id ?? "unassigned"} className="rounded-lg border border-line-soft px-2.5 py-1.5">
          <div className="flex items-start justify-between gap-2 text-xs font-medium text-ink">
            {team.person ? <ActorName actor={{ name: t(team.person.role), human: true }} /> : <span>{t(PEOPLE.noLead)}</span>}
            <span className="shrink-0 text-[11px] font-normal tabular-nums text-muted">{t(PEOPLE.teamSize, { n: fmt.int(team.workers.length) })}</span>
          </div>
          <div className="mt-1 flex flex-col items-start gap-0.5">
            {team.workers.map((w) => (
              <button key={w.id} type="button" className="text-left text-[11px] leading-snug text-ink-2 hover:underline" onClick={() => focusWorker(w.id)}>{w.name}</button>
            ))}
          </div>
        </li>
      ))}
    </ul>
  );
}
