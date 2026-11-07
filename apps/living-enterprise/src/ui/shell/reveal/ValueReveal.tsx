/**
 * Value Reveal: the moment a mission ends, over the wide shot of the office. The stage dims and the
 * chrome dims with it (AppShell reads the same store; only the rail stays), so the reveal has the
 * screen: the chain's logo when the mission serves one (RevealBrand), the mission's title, then the headline value counting up very large and centred, with time
 * saved, steps succeeded, the cost of execution reconciled and who approved, and the period total as a
 * secondary line; under it the evidence strip, one card per step; then "Tiếp tục", which brings the
 * chrome back, where the KPI strip counts up to that total. A run that stopped shows where, why and no
 * value. Fires once per run (revealStore). Demo Mode only. Reduced motion: no count-up, no staging,
 * one static layout. Sized to the stage between the header and the timeline, so it fits 1280×720
 * without clipping; a taller case scrolls inside the card.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { missionEconomy } from "@/domain/economics";
import { selectMission, useStore } from "@/engine/store";
import { t, useLocale } from "@/i18n";
import { Button } from "@/ui/common";
import { BOTTOM_INSET, MARGIN, RAIL_W, TOP_INSET } from "../layout";
import { allSelfHosted } from "../selfHosted";
import { rightInset } from "../useHudSlot";
import type { MissionEnd } from "./endGuard";
import { EvidenceStrip } from "./EvidenceStrip";
import { RevealBrand } from "./RevealBrand";
import { REVEAL_MSG as MSG } from "./messages";
import { periodKpis } from "./periodTotals";
import { SuccessHeadline, StoppedHeadline } from "./RevealHeadline";
import { approversOf, evidenceOf, failurePointOf } from "./revealModel";
import { useReveal } from "./revealStore";
import { REVEAL_EVIDENCE_MS, REVEAL_TITLE_MS, REVEAL_VALUE_MS } from "./timing";

const EASE = [0.2, 0.8, 0.2, 1] as const;

export function ValueReveal({ end, onContinue }: { end: MissionEnd; onContinue: () => void }) {
  useLocale();
  const systemReduced = useReducedMotion() ?? false;
  const storeReduced = useStore((s) => s.reducedMotion);
  const reduced = systemReduced || storeReduced;
  const mission = useStore(selectMission);
  const snapshot = useStore((s) => s.snapshot);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const autoPilot = useStore((s) => s.autoPilot);
  const inset = useStore(rightInset);
  const recorded = useReveal((s) => s.recorded);
  const sectionRef = useRef<HTMLElement>(null);
  // 0: dimmed · 1: title · 2: number · 3: evidence + continue. Reduced motion starts at 3.
  const [stage, setStage] = useState(reduced ? 3 : 0);

  useEffect(() => {
    if (reduced) { setStage(3); return; }
    setStage(0);
    const timers = [
      window.setTimeout(() => setStage(1), REVEAL_TITLE_MS),
      window.setTimeout(() => setStage(2), REVEAL_VALUE_MS),
      window.setTimeout(() => setStage(3), REVEAL_EVIDENCE_MS),
    ];
    return () => timers.forEach((id) => window.clearTimeout(id));
  }, [end.seq, reduced]);

  // A mission the executive ran: the way on is one key away. The attract loop keeps the focus where it was.
  useEffect(() => {
    if (stage >= 3 && !autoPilot) sectionRef.current?.querySelector<HTMLButtonElement>('[data-testid="reveal-continue"]')?.focus({ preventScroll: true });
  }, [stage, autoPilot]);

  const econ = useMemo(() => missionEconomy(mission, snapshot), [mission, snapshot]);
  const selfHosted = useMemo(() => allSelfHosted(mission.events.flatMap((ev) => (ev.type === "tokens" ? [ev.model] : []))), [mission]);
  const cards = useMemo(() => evidenceOf(mission, snapshot, workers, humans), [mission, snapshot, workers, humans]);
  const approvers = useMemo(() => approversOf(mission, snapshot, workers, humans), [mission, snapshot, workers, humans]);
  const failure = useMemo(() => (end.phase === "stopped" ? failurePointOf(mission, snapshot) : null), [end.phase, mission, snapshot]);
  // The period's value with every run of this session recorded, this one included (revealStore).
  const periodTotalUsd = useMemo(() => periodKpis(workers).businessValueUsd + recorded.valueUsd, [workers, recorded]);
  const fade = (on: boolean, dy = 8) => (reduced
    ? { initial: false as const, animate: { opacity: 1, y: 0 } }
    : { initial: { opacity: 0, y: dy }, animate: on ? { opacity: 1, y: 0 } : { opacity: 0, y: dy }, transition: { duration: 0.5, ease: EASE } });

  return (
    <>
      <motion.div
        aria-hidden
        data-testid="reveal-backdrop"
        className="pointer-events-none fixed inset-0 z-[5] bg-bg/85"
        initial={reduced ? false : { opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: reduced ? 0 : 0.6 }}
      />
      {/* Above the HUD and the command dock (z-20), below the profile drawer (z-30) a card may open. */}
      <div
        className="pointer-events-none fixed z-[25] flex items-center justify-center"
        style={{ left: MARGIN + RAIL_W + MARGIN, right: inset, top: TOP_INSET, bottom: BOTTOM_INSET }}
      >
        <motion.section
          ref={sectionRef}
          role="region"
          aria-label={t(MSG.region)}
          aria-live="polite"
          data-testid="value-reveal"
          data-phase={end.phase}
          data-stage={stage}
          onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); onContinue(); } }}
          initial={reduced ? false : { opacity: 0, scale: 0.98 }}
          animate={{ opacity: 1, scale: 1 }}
          exit={{ opacity: 0, scale: 0.98, transition: { duration: 0.35 } }}
          transition={{ duration: reduced ? 0 : 0.5, ease: EASE }}
          className="glass-strong scroll-thin pointer-events-auto flex max-h-full w-[min(1120px,100%)] flex-col gap-3 overflow-y-auto rounded-[var(--radius-card)] px-6 py-4"
        >
          <motion.div {...fade(stage >= 1)} className="shrink-0">
            <RevealBrand missionId={mission.id} />
            {end.phase === "completed"
              ? <SuccessHeadline mission={mission} econ={econ} selfHosted={selfHosted} approvers={approvers} periodTotalUsd={periodTotalUsd} animate={!reduced} show={stage >= 2} />
              : <StoppedHeadline mission={mission} econ={econ} selfHosted={selfHosted} failure={failure} workers={workers} />}
          </motion.div>
          <motion.div {...fade(stage >= 3, 12)} className="shrink-0">
            <EvidenceStrip
              cards={cards}
              focusStepId={failure?.step.id ?? null}
              action={(
                <Button variant="primary" size="sm" data-testid="reveal-continue" className="min-w-[120px]" onClick={onContinue} disabled={stage < 3}>
                  {t(MSG.continue)}
                </Button>
              )}
            />
          </motion.div>
        </motion.section>
      </div>
    </>
  );
}
