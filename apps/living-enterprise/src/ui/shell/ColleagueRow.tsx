/**
 * One roster row. Worker names are long ("An Điều Tra Đơn Hàng Thanh Toán") and are how people tell
 * colleagues apart, so the name gets its own line and wraps rather than truncates; chips go below.
 * Subscribes only to ITS worker's state/selection so a tick re-renders one row at most.
 */
import { memo } from "react";
import clsx from "clsx";
import { Crosshair } from "lucide-react";
import { useStore } from "@/engine/store";
import type { Worker } from "@/domain/types";
import { defineMessages, t } from "@/i18n";
import { KIND_TONE, STATE_LABEL, STATE_TONE } from "@/ui/labels";
import { Chip, IconButton } from "@/ui/common";
import { AvatarDisc } from "./AvatarDisc";
import { selectEffectiveWorkerState } from "./missionStatus";

export const KIND_SHORT = defineMessages({
  ai: { vi: "AI", en: "AI" },
  automation: { vi: "Tự động hoá", en: "Automation" },
  unknown: { vi: "Chưa rõ loại", en: "Kind not known" },
});

const MSG = defineMessages({
  focus: { vi: "Tập trung camera vào {name}", en: "Focus camera on {name}" },
  select: { vi: "Mở hồ sơ {name}", en: "Open profile of {name}" },
});

function ColleagueRowView({ worker, compact }: { worker: Worker; compact: boolean }) {
  const state = useStore((s) => selectEffectiveWorkerState(s, worker.id));
  const selected = useStore((s) => s.selectedWorkerId === worker.id);
  const hovered = useStore((s) => s.hoveredWorkerId === worker.id);
  const selectWorker = useStore((s) => s.selectWorker);
  const hoverWorker = useStore((s) => s.hoverWorker);
  const focusWorker = useStore((s) => s.focusWorker);
  const offline = state === "OFFLINE";
  const busy = state === "WORKING" || state === "COLLABORATING";

  return (
    <li
      data-testid={`colleague-${worker.id}`}
      data-state={state}
      className={clsx(
        "group flex items-center gap-1 rounded-xl pr-1 transition-colors",
        selected ? "bg-accent-soft ring-1 ring-accent" : hovered ? "bg-card-2" : "hover:bg-card-2",
      )}
      onMouseEnter={() => hoverWorker(worker.id)}
      onMouseLeave={() => hoverWorker(null)}
    >
      <button
        type="button"
        onClick={() => selectWorker(worker.id)}
        aria-pressed={selected}
        aria-label={t(MSG.select, { name: worker.name })}
        title={`${worker.name} · ${t(worker.role)}`}
        className={clsx("flex min-w-0 flex-1 items-center gap-2.5 rounded-xl text-left", compact ? "px-2 py-1" : "px-2 py-1.5")}
      >
        <AvatarDisc name={worker.name} kind={worker.kind} look={worker.look} size={compact ? "sm" : "md"} glow={busy} className={offline ? "opacity-50" : undefined} />
        <span className="min-w-0 flex-1">
          <span data-testid="colleague-name" className={clsx("block break-words font-medium leading-tight", offline ? "text-muted" : "text-ink", compact ? "text-xs" : "text-[13px]")}>{worker.name}</span>
          <span className="mt-0.5 flex flex-wrap items-center gap-1">
            <Chip tone={KIND_TONE[worker.kind]} className="whitespace-nowrap px-1.5 py-0 text-[10px]">{t(KIND_SHORT[worker.kind])}</Chip>
            <Chip tone={STATE_TONE[state]} pulse={busy} className="whitespace-nowrap py-0 text-[10px]">{t(STATE_LABEL[state])}</Chip>
          </span>
        </span>
      </button>
      <IconButton
        label={t(MSG.focus, { name: worker.name })}
        onClick={() => focusWorker(worker.id)}
        className="opacity-50 group-hover:opacity-100 focus-visible:opacity-100"
      >
        <Crosshair aria-hidden className="h-4 w-4" />
      </IconButton>
    </li>
  );
}

/** Memoised: the roster re-renders its groups whenever any state flips, and a row only needs to when its own props do (Gate 6B: 61 rows and their icons re-rendered on every flip, closed panel included). */
export const ColleagueRow = memo(ColleagueRowView);
