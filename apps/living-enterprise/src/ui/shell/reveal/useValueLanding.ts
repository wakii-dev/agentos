/**
 * The KPI strip absorbs a mission's value. When the reveal leaves the stage (Tiếp tục, or the attract
 * loop moving on) the strip's period figures count from what they showed to what is now recorded,
 * the value tile pulses once and its label says what just arrived, for a few seconds. One truth with
 * the reveal (revealStore): the reveal's "Tổng hôm nay" is the number the strip then counts up to.
 * Only a mission that finished every step lands anything: a stopped run records no value.
 *
 * The chip is derived in render from the store's landing (not set in an effect), so the very first
 * frame after the reveal leaves already counts from the old total: no flash of the new one.
 */
import { useEffect, useState } from "react";
import { useStore } from "@/engine/store";
import { t } from "@/i18n";
import type { KpiLanding } from "../KpiCard";
import { money } from "../money";
import { REVEAL_MSG as MSG } from "./messages";
import { useReveal, useRevealDriver, type Recorded } from "./revealStore";
import { LANDING_MS } from "./timing";

export interface ValueLanding {
  /** The "+$X vừa ghi nhận" moment on the value tile, while it lasts. */
  chip: KpiLanding | null;
  /** Added to the period figures. */
  shown: Recorded;
  /** Where the count-up starts; equals `shown` when nothing is landing. */
  from: Recorded;
  /** Count the figures up (false with reduced motion or when nothing is landing). */
  animate: boolean;
}

export function useValueLanding(): ValueLanding {
  useRevealDriver();
  const reduced = useStore((s) => s.reducedMotion);
  const landedSeq = useReveal((s) => s.landedSeq);
  const landed = useReveal((s) => s.landed);
  const shown = useReveal((s) => s.shown);
  const from = useReveal((s) => s.from);
  // The landing whose chip has already let go.
  const [expiredSeq, setExpiredSeq] = useState(0);

  useEffect(() => {
    if (landedSeq === 0) return;
    const hide = window.setTimeout(() => setExpiredSeq(landedSeq), LANDING_MS);
    return () => window.clearTimeout(hide);
  }, [landedSeq]);

  const chip: KpiLanding | null = landedSeq !== 0 && expiredSeq !== landedSeq
    ? { key: landedSeq, text: t(MSG.landing, { value: money(landed.valueUsd) }), animate: !reduced }
    : null;
  return { chip, shown, from: chip ? from : shown, animate: chip !== null && !reduced };
}
