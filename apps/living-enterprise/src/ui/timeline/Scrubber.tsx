/** Range scrubber over mission time: the longest delay as a band, ticks for approval · failure · completion. */
import { useMemo } from "react";
import clsx from "clsx";
import { selectMission, useStore } from "@/engine/store";
import { fmt, t, useLocale } from "@/i18n";
import { timelineMarks, type MarkKind } from "./marks";
import { TIMELINE_MSG as MSG } from "./messages";

const TICK_CLASS: Record<MarkKind, string> = {
  approval: "h-1.5 w-0.5 bg-status-warn",
  failed: "-top-0.5 h-2.5 w-1 bg-status-err",
  completed: "h-1.5 w-0.5 bg-status-ok",
};

export function Scrubber() {
  useLocale();
  const mission = useStore(selectMission);
  const tMs = useStore((s) => s.tMs);
  const seek = useStore((s) => s.seek);
  const marks = useMemo(() => timelineMarks(mission), [mission]);
  const at = (ms: number) => (mission.durationMs > 0 ? (ms / mission.durationMs) * 100 : 0);
  const pct = at(tMs);
  const band = marks.bottleneck;

  return (
    <div className="min-w-0 flex-1 px-1">
      <input
        data-testid="scrubber"
        type="range"
        min={0}
        max={mission.durationMs}
        step={1000}
        value={Math.round(tMs)}
        onChange={(e) => seek(Number(e.target.value))}
        aria-label={t(MSG.scrubber)}
        aria-valuetext={`${fmt.clock(mission.startedAt, tMs)} · ${fmt.duration(tMs)}`}
        className="block h-4 w-full cursor-pointer"
      />
      <div aria-hidden className="relative h-1.5">
        {band && (
          <span
            data-mark="bottleneck"
            className="absolute top-0 h-1.5 rounded-sm bg-status-warn/35"
            style={{ left: `${at(band.startT)}%`, width: `${at(band.durationMs)}%` }}
          />
        )}
        {marks.ticks.map((m, i) => (
          <span
            key={`${m.t}-${i}`}
            data-mark={m.kind}
            className={clsx("absolute top-0 rounded-full", TICK_CLASS[m.kind], m.t <= tMs ? "opacity-100" : "opacity-45")}
            style={{ left: `calc(${at(m.t)}% - 1px)` }}
          />
        ))}
        <span className="absolute -top-0.5 h-2.5 w-px bg-ink/40" style={{ left: `${pct}%` }} />
      </div>
    </div>
  );
}
