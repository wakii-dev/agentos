/**
 * Stepping between events. Play, speed and the scrubber live in the bottom timeline bar: one of each
 * on screen. The status chip stays here because it says whether this run failed.
 */
import { SkipBack, SkipForward } from "lucide-react";
import { t } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { Chip, IconButton } from "@/ui/common";
import { eventJump } from "./insights";
import { TRANSPORT } from "./messages";

function StepButton({ dir }: { dir: -1 | 1 }) {
  const seek = useStore((s) => s.seek);
  const target = useStore((s) => eventJump(selectMission(s), s.tMs, dir));
  const label = t(dir > 0 ? TRANSPORT.nextEvent : TRANSPORT.prevEvent);
  return (
    <IconButton label={label} disabled={target === null} data-testid={dir > 0 ? "event-next" : "event-prev"} onClick={() => { if (target !== null) seek(target); }}>
      {dir > 0 ? <SkipForward size={15} aria-hidden /> : <SkipBack size={15} aria-hidden />}
    </IconButton>
  );
}

export function EventJumps() {
  const playback = useStore((s) => s.playback);
  const failed = useStore((s) => s.snapshot.status === "finished" && s.snapshot.failedSteps > 0);
  const tone = failed ? "err" : playback === "running" ? "info" : playback === "finished" ? "ok" : playback === "paused" ? "warn" : "idle";
  return (
    <div className="flex items-center gap-1">
      <StepButton dir={-1} />
      <span className="text-[11px] text-muted">{t(TRANSPORT.events)}</span>
      <StepButton dir={1} />
      <Chip tone={tone} pulse={playback === "running"} testId="transport-status" className="ml-auto">{t(failed ? TRANSPORT.failed : TRANSPORT[playback])}</Chip>
    </div>
  );
}
