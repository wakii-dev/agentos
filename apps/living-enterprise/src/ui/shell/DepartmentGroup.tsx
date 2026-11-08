/**
 * One department of the roster, by person: each lead with their team under them, so one person over
 * many workers reads at a glance. With no leads visible (Live Mode, or a filter) it is a flat list.
 */
import { memo } from "react";
import clsx from "clsx";
import { useStore } from "@/engine/store";
import type { Department, HumanColleague, Worker } from "@/domain/types";
import { defineMessages, t } from "@/i18n";
import { ColleagueRow } from "./ColleagueRow";
import { HumanRow } from "./HumanRow";
import { groupDepartment } from "./team";

const MSG = defineMessages({
  focusDept: { vi: "Tập trung camera vào {dept}", en: "Focus camera on {dept}" },
  both: { vi: "{d} số · {h} nhân viên", en: "{d} digital · {h} employees" },
  people: { vi: "{h} nhân viên", en: "{h} employees" },
});

function DepartmentGroupView({ dept, workers, people, compact }: { dept: Department; workers: readonly Worker[]; people: readonly HumanColleague[]; compact: boolean }) {
  const focused = useStore((s) => s.focusedDepartment === dept.id);
  const focusDepartment = useStore((s) => s.focusDepartment);
  const name = t(dept.name);
  const { teams, unassigned } = groupDepartment(dept.id, workers, people);
  const digital = workers.filter((w) => w.department === dept.id).length;
  if (teams.length === 0 && unassigned.length === 0) return null;

  return (
    <div data-testid={`dept-${dept.id}`} className={clsx("rounded-xl p-1 transition", focused && "bg-accent-soft/40 ring-1 ring-accent")}>
      <button
        type="button"
        aria-pressed={focused}
        aria-label={t(MSG.focusDept, { dept: name })}
        onClick={() => focusDepartment(focused ? null : dept.id)}
        className="flex w-full items-center gap-2 rounded-lg px-2 py-1 text-left hover:bg-card-2"
      >
        <span aria-hidden className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: dept.color }} />
        <span className="min-w-0 text-[11px] font-semibold uppercase tracking-wide text-ink-2">{name}</span>
        <span className="ml-auto whitespace-nowrap text-[11px] tabular-nums text-muted">
          {teams.length === 0 ? digital : digital === 0 ? t(MSG.people, { h: teams.length }) : t(MSG.both, { d: digital, h: teams.length })}
        </span>
      </button>
      <ul className="m-0 mt-0.5 flex list-none flex-col gap-0.5 p-0">
        {teams.map(({ lead, members }) => (
          <li key={lead.id} data-testid={`team-${lead.id}`}>
            <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
              <HumanRow human={lead} compact={compact} />
              {members.length > 0 && (
                <li>
                  <ul data-testid={`team-members-${lead.id}`} className="m-0 ml-[18px] flex list-none flex-col gap-0.5 border-l border-human/40 p-0 pl-1.5">
                    {members.map((w) => <ColleagueRow key={w.id} worker={w} compact={compact} />)}
                  </ul>
                </li>
              )}
            </ul>
          </li>
        ))}
        {unassigned.map((w) => <ColleagueRow key={w.id} worker={w} compact={compact} />)}
      </ul>
    </div>
  );
}

/** Renders again only when its department, the filtered lists or the density change (not on every tick). */
export const DepartmentGroup = memo(DepartmentGroupView);
