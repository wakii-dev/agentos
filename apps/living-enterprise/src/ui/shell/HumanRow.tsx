/** A human colleague in the roster: same interactions as a digital worker, warm accent, clear tag. */
import { memo } from "react";
import clsx from "clsx";
import { Crosshair } from "lucide-react";
import { selectWorkerState, useStore } from "@/engine/store";
import type { HumanColleague } from "@/domain/types";
import { defineMessages, t } from "@/i18n";
import { STATE_LABEL, STATE_TONE } from "@/ui/labels";
import { Chip, IconButton } from "@/ui/common";
import { AvatarDisc } from "./AvatarDisc";
import { HumanTag } from "./HumanTag";
import { teamOf } from "./team";

const MSG = defineMessages({
  focus: { vi: "Tập trung camera vào {name}", en: "Focus camera on {name}" },
  select: { vi: "Mở hồ sơ {name}", en: "Open profile of {name}" },
  leads: { vi: "Phụ trách {n} nhân viên số", en: "Leads {n} digital workers" },
});

function HumanRowView({ human, compact }: { human: HumanColleague; compact: boolean }) {
  const state = useStore((s) => selectWorkerState(s, human.id));
  const selected = useStore((s) => s.selectedWorkerId === human.id);
  const hovered = useStore((s) => s.hoveredWorkerId === human.id);
  const selectWorker = useStore((s) => s.selectWorker);
  const hoverWorker = useStore((s) => s.hoverWorker);
  const focusWorker = useStore((s) => s.focusWorker);
  const teamSize = useStore((s) => teamOf(human.id, s.workers).length);
  const name = t(human.role);

  return (
    <li
      data-testid={`human-${human.id}`}
      data-state={state}
      className={clsx("group flex items-center gap-1 rounded-xl pr-1 transition-colors", selected ? "bg-accent-soft ring-1 ring-accent" : hovered ? "bg-card-2" : "hover:bg-card-2")}
      onMouseEnter={() => hoverWorker(human.id)}
      onMouseLeave={() => hoverWorker(null)}
    >
      <button
        type="button"
        onClick={() => selectWorker(human.id)}
        aria-pressed={selected}
        aria-label={t(MSG.select, { name })}
        title={`${name} · ${t(human.responsibility)}`}
        className={clsx("flex min-w-0 flex-1 items-center gap-2.5 rounded-xl text-left", compact ? "px-2 py-1" : "px-2 py-1.5")}
      >
        <AvatarDisc name={name} kind="human" size={compact ? "sm" : "md"} glow={false} />
        <span className="min-w-0 flex-1">
          <span className={clsx("block break-words font-medium leading-tight text-ink", compact ? "text-xs" : "text-[13px]")}>{name}</span>
          <span className="mt-0.5 flex flex-wrap items-center gap-1">
            <HumanTag />
            {teamSize > 0 && <span data-testid="human-team-size" className="whitespace-nowrap text-[10px] font-medium leading-4 text-human">{t(MSG.leads, { n: teamSize })}</span>}
            <Chip tone={STATE_TONE[state]} className="whitespace-nowrap py-0 text-[10px]">{t(STATE_LABEL[state])}</Chip>
          </span>
        </span>
      </button>
      <IconButton label={t(MSG.focus, { name })} onClick={() => focusWorker(human.id)} className="opacity-50 group-hover:opacity-100 focus-visible:opacity-100">
        <Crosshair aria-hidden className="h-4 w-4" />
      </IconButton>
    </li>
  );
}

/** Memoised, like ColleagueRow: re-rendered only when its own props or store slices change. */
export const HumanRow = memo(HumanRowView);
