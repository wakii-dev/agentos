/**
 * Slim floating timeline. Row 1: transport + scrubber. Row 2: step chips. Row 3: the latest activity.
 * Only the clock and the scrubber subscribe to `tMs`; everything else keys off discrete snapshot
 * slices. The script is simulated, so Live Mode shows no script at all rather than a demo run beside
 * live states.
 */
import { useStore } from "@/engine/store";
import { COMMON, t, useLocale } from "@/i18n";
import { Chip } from "@/ui/common";
import { TIMELINE_H } from "./shell/layout";
import { Transport } from "./timeline/Transport";
import { Scrubber } from "./timeline/Scrubber";
import { StepStrip } from "./timeline/StepStrip";
import { ActivityTicker } from "./timeline/ActivityTicker";
import { TIMELINE_MSG as MSG } from "./timeline/messages";

export function TimelineBar() {
  useLocale();
  const live = useStore((s) => s.mode === "live");
  return (
    <section data-testid="timeline-bar" aria-label={t(MSG.bar)} style={{ height: TIMELINE_H }} className="glass pointer-events-auto relative flex flex-col justify-center gap-1 rounded-2xl px-3">
      {live ? (
        <div className="flex items-center gap-3" data-testid="timeline-live">
          <Chip tone="ok" className="shrink-0 whitespace-nowrap uppercase tracking-wider">{t(COMMON.live)}</Chip>
          <p className="m-0 text-xs text-muted">{t(MSG.liveOnly)}</p>
        </div>
      ) : (
        <>
          <div className="flex items-center gap-3">
            <Transport />
            <Scrubber />
          </div>
          <StepStrip />
          <ActivityTicker />
        </>
      )}
    </section>
  );
}
