/**
 * Mission HUD — what the timeline does not show. While a mission runs: what it has cost so far, plus
 * the approval it is waiting for. At the end the Value Reveal has the stage (shell/reveal); when the
 * executive continues, the value stays here as a record, or the fact that the run stopped. Title,
 * status, progress and the current worker belong to the timeline below and are not repeated here. It
 * moves out of the way of the active workers (shell/useHudSlot), so it never hides the person doing the
 * work. Same projection as the panels (missionEconomy), so the numbers cannot drift; labelled DEMO.
 * The end of a mission is one shared fact (shell/reveal/revealStore): this HUD drives it and shows the
 * reveal; the KPI strip and the chrome read it.
 */
import { useMemo, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useShallow } from "zustand/react/shallow";
import { MissionBeat, useHideOutsideDemo } from "@/ui/shell/MissionBeat";
import { useDiscreteSnapshot } from "@/ui/mission/useDiscreteSnapshot";
import { selectMissionPhase } from "@/ui/shell/missionStatus";
import { missionEconomy } from "@/domain/economics";
import { selectMission, useStore } from "@/engine/store";
import { defineMessages, fmt, t, useLocale } from "@/i18n";
import { DemoBadge } from "@/ui/common";
import { ApprovalCard } from "@/ui/shell/ApprovalCard";
import { selectApprovalGate } from "@/ui/shell/approvalGate";
import { money } from "@/ui/shell/money";
import { ValueReveal } from "@/ui/shell/reveal/ValueReveal";
import { selectRevealOpen, useMissionEnd, useReveal, useRevealDriver } from "@/ui/shell/reveal/revealStore";
import { aiCostText, allSelfHosted, SELF_HOSTED } from "@/ui/shell/selfHosted";
import { selectDrawerOpen, useHudSlot } from "@/ui/shell/useHudSlot";
import { MissionStopped, ValueMoment } from "@/ui/shell/ValueMoment";

const MSG = defineMessages({
  region: { vi: "Chi phí nhiệm vụ này", en: "This mission's cost" },
  tokens: { vi: "Token", en: "Tokens" },
  infra: { vi: "Hạ tầng", en: "Infrastructure" },
});

function CostRow({ label, value, title, testId }: { label: string; value: string; title?: string; testId?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-4 whitespace-nowrap" title={title}>
      <span className="text-[11px] leading-4 text-ink-2">{label}</span>
      <span data-testid={testId} className="text-xs font-semibold leading-4 tabular-nums text-ink">{value}</span>
    </div>
  );
}

function HudCard({ revealOpen, card }: { revealOpen: boolean; card: boolean }) {
  useLocale();
  const navigate = useNavigate();
  const systemReduced = useReducedMotion() ?? false;
  const storeReduced = useStore((s) => s.reducedMotion);
  const reduced = systemReduced || storeReduced;
  const mission = useStore(selectMission);
  // Discrete slices only: the snapshot object is replaced on every clock tick, and everything this
  // card shows (cost, tokens, steps, status) changes only when an event is crossed (Stage 6A profile).
  const snapshot = useDiscreteSnapshot();
  useStore((s) => s.snapshot.status);
  const phase = useStore(selectMissionPhase);
  const panelOpen = useStore((s) => s.panelOpen);
  const drawerOpen = useStore(selectDrawerOpen);
  const workers = useStore((s) => s.workers);
  const gate = useStore(useShallow(selectApprovalGate));
  const ref = useRef<HTMLDivElement>(null);
  const { slot, x, y } = useHudSlot(ref);

  const econ = missionEconomy(mission, snapshot);
  // $0 is the right answer on self-hosted models. Say so, or it reads as a counter that is stuck.
  const selfHosted = useMemo(() => allSelfHosted(mission.events.flatMap((ev) => (ev.type === "tokens" ? [ev.model] : []))), [mission]);
  const succeeded = phase === "completed";
  const stopped = phase === "stopped";
  // The running cost is a stage readout. With a panel or a profile open, those hold the detail and it
  // would float alone beside them. Approval always shows: it asks for attention. Value and "stopped"
  // wait while the reveal holds the stage, then stay here as the record.
  // `card` off (display "watch"): only the approval, which asks the executive for a decision.
  const showCost = card && !succeeded && !stopped && !panelOpen && !drawerOpen;
  const record = card && succeeded && !revealOpen;
  const stoppedRecord = card && stopped && !revealOpen;

  return (
    <div
      ref={ref}
      className="pointer-events-none fixed left-0 top-0 z-20 w-max transition-transform duration-500 ease-out"
      style={{ transform: `translate3d(${x}px, ${y}px, 0)` }}
    >
      {(gate || record || stoppedRecord || showCost) && (
        <motion.section
          data-testid="mission-hud"
          data-slot={slot}
          aria-label={t(MSG.region)}
          initial={reduced ? false : { opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={reduced ? { duration: 0 } : { duration: 0.4 }}
          className="glass pointer-events-auto flex flex-col gap-2 rounded-xl p-1.5"
        >
          {gate && <ApprovalCard gate={gate} />}
          {record && <ValueMoment econ={econ} snapshot={snapshot} selfHosted={selfHosted} onDetails={() => navigate("/mission")} />}
          {showCost && (
            <div className="px-1">
              <header className="flex items-center justify-between gap-3">
                <span className="whitespace-nowrap text-[10px] font-medium uppercase tracking-wide text-ink-2">{t(MSG.region)}</span>
                <DemoBadge />
              </header>
              <div className="mt-0.5">
                <CostRow label={t(MSG.tokens)} value={fmt.tokens(econ.totalTokens)} testId="hud-run-tokens" />
                <CostRow label={t(SELF_HOSTED.aiCost)} value={aiCostText(econ.llmCostUsd, selfHosted)} title={selfHosted ? t(SELF_HOSTED.hint) : undefined} testId="hud-run-ai" />
                <CostRow label={t(MSG.infra)} value={money(econ.infraCostUsd)} testId="hud-run-infra" />
              </div>
            </div>
          )}
          {stoppedRecord && <MissionStopped mission={mission} snapshot={snapshot} workers={workers} />}
        </motion.section>
      )}
    </div>
  );
}

/**
 * `card`: the mission card layer (display.missionHud, lifted by a mission the executive gave). Off, the
 * HUD keeps only what needs the executive: an approval, and the Value Reveal, which always shows.
 */
export function MissionHud({ card = true }: { card?: boolean }) {
  useRevealDriver();
  const demoHost = useRef<HTMLDivElement>(null);
  useHideOutsideDemo(demoHost, "contents");
  const visible = useStore((s) => s.mode === "demo" && s.intro === "done" && s.snapshot.status !== "idle");
  const demo = useStore((s) => s.mode === "demo");
  const end = useMissionEnd();
  const open = useReveal(selectRevealOpen);
  const dismiss = useReveal((s) => s.dismiss);
  const revealOpen = demo && open;
  return (
    <>
      {card && <MissionBeat />}
      {/*
        Demo only. The scripted card and the reveal's figures leave at the switch to Live itself (R-28): the host
        is hidden in the store write, before React re-renders the office, and the reveal is not faded out.
      */}
      {demo && (
        <div ref={demoHost} style={{ display: "contents" }} data-testid="mission-hud-demo">
          {visible && <HudCard revealOpen={revealOpen} card={card} />}
          <AnimatePresence>
            {revealOpen && end && <ValueReveal key={end.seq} end={end} onContinue={dismiss} />}
          </AnimatePresence>
        </div>
      )}
    </>
  );
}
