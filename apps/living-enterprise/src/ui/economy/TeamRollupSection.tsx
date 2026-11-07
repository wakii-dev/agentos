/** The leadership question: what does each person's team of digital workers cost and return? */
import { useMemo } from "react";
import { COMMON, fmt, t } from "@/i18n";
import { useStore } from "@/engine/store";
import { Disclosure, usd } from "@/ui/charts";
import { ActorName } from "@/ui/collab/HumanTag";
import { PEOPLE } from "@/ui/collab/messages";
import type { WorkforceEconomy } from "./useWorkforceEconomy";
import { Hint } from "./SalarySections";
import { teamRollups } from "./teams";
import { ECON } from "./messages";

const whole = (v: number) => usd(v, 0);
const HEAD = "px-1 pb-1.5 text-right align-bottom font-medium";
const NUM = "px-1 py-1 text-right align-top tabular-nums text-ink";

function EstimatedHead({ label }: { label: string }) {
  return <th scope="col" className={HEAD}>{label}<span className="block whitespace-nowrap font-normal">{t(COMMON.estimated)}</span></th>;
}

export function TeamRollupSection({ wf }: { wf: WorkforceEconomy }) {
  const humans = useStore((s) => s.humans);
  const teams = useMemo(() => teamRollups(wf.rows, humans), [wf.rows, humans]);
  if (teams.length === 0) return null;
  const sum = (pick: (x: (typeof teams)[number]) => number) => teams.reduce((a, x) => a + pick(x), 0);
  return (
    <Disclosure title={t(ECON.teamsTitle)} meta={t(ECON.teamsMeta, { n: fmt.int(teams.filter((x) => x.person).length) })} defaultOpen testId="economy-teams">
      <Hint>{t(ECON.teamsHint)}</Hint>
      <table className="w-full border-collapse text-xs">
        <caption className="sr-only">{t(ECON.teamsTitle)}</caption>
        <thead className="text-[10px] leading-tight text-muted">
          <tr>
            <th scope="col" className="px-1 pb-1.5 text-left align-bottom font-medium">{t(ECON.teamOf)}</th>
            <th scope="col" className={HEAD}>{t(ECON.teamCost)}</th>
            <EstimatedHead label={t(ECON.teamValue)} />
            <EstimatedHead label={t(ECON.teamHours)} />
          </tr>
        </thead>
        <tbody>
          {teams.map((x) => (
            <tr key={x.person?.id ?? "unassigned"} className="border-t border-line-soft">
              <th scope="row" className="px-1 py-1 text-left font-normal leading-snug text-ink">
                {x.person ? <ActorName actor={{ name: t(x.person.role), human: true }} /> : t(PEOPLE.noLead)}
                <span className="block text-[11px] text-muted">{t(PEOPLE.teamSize, { n: fmt.int(x.workerCount) })}</span>
              </th>
              <td className={NUM}>{whole(x.costUsd)}</td>
              <td className={NUM}>{whole(x.valueUsd)}</td>
              <td className={NUM}>{fmt.hours(x.hours)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t border-line-strong font-medium">
            <th scope="row" className="px-1 py-1 text-left font-medium text-ink">{t(ECON.teamsTotal)}</th>
            <td className={NUM}>{whole(sum((x) => x.costUsd))}</td>
            <td className={NUM}>{whole(sum((x) => x.valueUsd))}</td>
            <td className={NUM}>{fmt.hours(sum((x) => x.hours))}</td>
          </tr>
        </tfoot>
      </table>
    </Disclosure>
  );
}
