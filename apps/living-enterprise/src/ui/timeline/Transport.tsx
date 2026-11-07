/** Transport row: play/pause · reset · speed · mission title · clock · playback status. Nothing here wraps. */
import { Pause, Play, RotateCcw } from "lucide-react";
import { selectMission, SPEEDS, useStore } from "@/engine/store";
import type { Mission } from "@/domain/types";
import { fmt, t, useLocale } from "@/i18n";
import { Chip, IconButton } from "@/ui/common";
import { isEnded, PHASE_VIEW, selectMissionPhase } from "@/ui/shell/missionStatus";
import { TIMELINE_MSG as MSG } from "./messages";

/**
 * Only this leaf ticks with tMs. Fixed width: the row must not jitter as the digits change. It stops
 * where the mission ended: the script has a tail after `mission.completed`, and "Hoàn tất" beside a
 * running clock is a contradiction.
 */
function Clock({ mission, ended }: { mission: Mission; ended: boolean }) {
  const tMs = useStore((s) => s.tMs);
  const shown = ended ? Math.min(tMs, mission.events[mission.events.length - 1]?.t ?? tMs) : tMs;
  return (
    <span className="w-[126px] shrink-0 whitespace-nowrap font-mono text-[11px] tabular-nums text-ink-2" data-testid="clock">
      {fmt.clock(mission.startedAt, shown)}
      <span className="text-muted"> · {fmt.duration(shown)}</span>
    </span>
  );
}

export function Transport() {
  useLocale();
  const mission = useStore(selectMission);
  const playback = useStore((s) => s.playback);
  const speed = useStore((s) => s.speed);
  const autoPilot = useStore((s) => s.autoPilot);
  const pause = useStore((s) => s.pause);
  const resume = useStore((s) => s.resume);
  const reset = useStore((s) => s.reset);
  const restart = useStore((s) => s.startMission);
  const setSpeed = useStore((s) => s.setSpeed);
  const phase = useStore(selectMissionPhase);
  const ended = isEnded(phase);
  const playing = playback === "running" && !ended;
  const status = PHASE_VIEW[phase];

  return (
    <div className="flex shrink-0 items-center gap-1.5" data-testid="transport">
      <IconButton
        data-testid="play-button"
        label={t(ended ? MSG.restart : playing ? MSG.pause : MSG.play)}
        aria-pressed={playing}
        onClick={() => (ended ? restart() : playing ? pause() : resume())}
        className="h-7! w-7! bg-accent text-accent-ink hover:bg-accent hover:text-accent-ink hover:brightness-110"
      >
        {playing ? <Pause aria-hidden className="h-3.5 w-3.5" /> : <Play aria-hidden className="h-3.5 w-3.5" />}
      </IconButton>
      <IconButton data-testid="reset-button" label={t(MSG.reset)} onClick={reset} className="h-7! w-7!">
        <RotateCcw aria-hidden className="h-3.5 w-3.5" />
      </IconButton>
      <select
        aria-label={t(MSG.speed)}
        value={speed}
        onChange={(e) => setSpeed(Number(e.target.value))}
        className="h-7 rounded-lg bg-card-2 px-1 font-mono text-[11px] text-ink"
        data-testid="speed-select"
      >
        {SPEEDS.map((x) => <option key={x} value={x}>×{x}</option>)}
      </select>
      <span className="ml-1.5 whitespace-nowrap text-[13px] font-semibold text-ink" title={t(mission.prompt)}>{t(mission.title)}</span>
      <Clock mission={mission} ended={ended} />
      {/* A steady slot: the scrubber must not shift whenever the status word changes length. */}
      <span className="inline-flex min-w-[112px] shrink-0" data-phase={phase}>
        <Chip tone={status.tone} pulse={status.pulse} className="whitespace-nowrap" testId="timeline-status">{t(status.msg)}</Chip>
      </span>
      {autoPilot && (
        <span title={t(MSG.autopilotHint)} className="inline-flex shrink-0">
          <Chip tone="ai" className="whitespace-nowrap" testId="autopilot-chip">{t(MSG.autopilot)}</Chip>
        </span>
      )}
    </div>
  );
}
