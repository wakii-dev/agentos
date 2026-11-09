/**
 * Enterprise X-Ray controls (spec R-24, R-21; T-14): the Header button ("Xuyên thấu", key X, Esc leaves) and,
 * while on, the 5-lens strip with the one legend of the lens (bottom centre), the department cards over the
 * floor, and the left card: every department ranked, or the one in focus with what waits there (Bottleneck).
 *
 * Mounted: `XrayOverlay` in App.tsx over the stage. Owner 2026-11-08 (fewer features on the main screen): the header
 * button left the header; X-Ray opens from the "Thêm" menu (ui/shell/moreFeatures.ts → `setXrayOn`), which also holds
 * the X / Esc keys. `XrayToggle` (button + keys) is kept for a header that wants it back.
 * State: `store.xray` + `setXray(on, lens?)`; every number from
 * engine/xray.ts on `selectFeed` (useXrayView.ts). Only on the office view, out of the way of the intro, the
 * day replay and Presentation Mode.
 */
import { X } from "lucide-react";
import { t, useLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import { IconButton } from "@/ui/common";
import { BOTTOM_INSET, MARGIN, PODS_BAND_H, RAIL_W, TOP_BAND_BOTTOM, commandDockBottom } from "@/ui/shell/layout";
import { useLayer } from "@/ui/shell/useLayer";
import { LensStrip, XrayLegend } from "./XrayLegend";
import { XrayLabels } from "./XrayLabels";
import { XrayPanel } from "./XrayPanel";
import { setXrayOn, useXrayKeys, XrayToggleButton } from "./XrayToggle";
import { useXrayView } from "./useXrayView";
import { XRAY_MSG as MSG } from "./messages";

/** Room for the command pill under the strip. */
const PILL_H = 52;

export function XrayToggle() {
  useXrayKeys();
  return <XrayToggleButton />;
}

export function XrayOverlay() {
  useLocale();
  const on = useStore((s) => s.xray.on);
  const lens = useStore((s) => s.xray.lens);
  const shown = useStore((s) => s.intro === "done" && s.view === "office" && !s.day.playing && !s.presentation.active);
  const timeline = useLayer("timeline");
  const read = useXrayView();
  if (!on || !shown || !read) return null;
  const view = read.all[lens];
  const top = TOP_BAND_BOTTOM + PODS_BAND_H + MARGIN;
  return (
    <div data-testid="xray-overlay" data-xray="on" data-xray-lens={lens} role="region" aria-label={t(MSG.region)}>
      <XrayLabels view={view} />
      <div className="pointer-events-none fixed z-20 flex items-start" style={{ left: MARGIN + RAIL_W + MARGIN, top, bottom: BOTTOM_INSET + PILL_H + 120 }}>
        <XrayPanel all={read.all} lens={lens} feed={read.feed} />
      </div>
      <div className="pointer-events-none fixed inset-x-0 z-20 flex justify-center" style={{ bottom: commandDockBottom(timeline) + PILL_H }}>
        <div data-testid="xray-dock" className="glass pointer-events-auto relative w-[min(640px,calc(100vw-160px))] rounded-[var(--radius-card)] border border-line-soft px-4 pb-2.5 pt-2 shadow-[var(--shadow-card)]">
          <IconButton label={t(MSG.close)} data-testid="xray-close" onClick={() => setXrayOn(false)} className="absolute right-1.5 top-1.5">
            <X aria-hidden className="h-4 w-4" />
          </IconButton>
          <LensStrip lens={lens} />
          <div className="mt-2"><XrayLegend view={view} /></div>
        </div>
      </div>
    </div>
  );
}
