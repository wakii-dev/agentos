/**
 * The moment a mission is given: the executive's instruction appears on the stage, the coordinator
 * takes it, the team mobilises. Under four seconds, never takes the pointer. Reduced motion shows the
 * three lines at once, still and briefly. It sits at the top of the free stage, clear of the
 * presentation card at the bottom, so it plays during Presentation Mode too.
 */
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { selectMission, useStore } from "@/engine/store";
import { defineMessages, t, useLocale } from "@/i18n";
import { actorName } from "./actors";
import { AvatarDisc } from "./AvatarDisc";
import { MARGIN, PODS_BAND_H, RAIL_W, TOP_BAND_BOTTOM } from "./layout";
import { isMissionStart } from "./missionStatus";
import { rightInset } from "./useHudSlot";

const MSG = defineMessages({
  instruction: { vi: "Lãnh đạo giao việc", en: "The executive's instruction" },
  receives: { vi: "{name} nhận nhiệm vụ", en: "{name} takes the mission" },
  mobilised: { vi: "{n} nhân viên số vào việc", en: "{n} digital workers mobilised" },
});

/** Beat timeline (ms). `BEAT_HIDE_MS` plus the fade stays under the four seconds asked for. */
export const BEAT_RECEIVER_MS = 1400;
export const BEAT_TEAM_MS = 2400;
export const BEAT_HIDE_MS = 3500;
export const BEAT_FADE_MS = 300;
const BEAT_HIDE_REDUCED_MS = 3000;

/**
 * Scripted (Demo) chrome is hidden in the very store write that switches to Live, before React renders: the
 * Live switch re-renders the whole office in one long task (~0.8 s on the GPU lane), and until that commit
 * the browser could still paint the Demo line. `display` is the element's own value in Demo ("" or
 * "contents"); React never sets `display` on it, so the two writers do not fight.
 */
export function useHideOutsideDemo(ref: RefObject<HTMLElement | null>, display = ""): void {
  useLayoutEffect(() => {
    const apply = (mode: string) => { if (ref.current) ref.current.style.display = mode === "demo" ? display : "none"; };
    apply(useStore.getState().mode);
    return useStore.subscribe((s) => s.mode, apply);
  }, [ref, display]);
}

export function MissionBeat() {
  useLocale();
  const systemReduced = useReducedMotion() ?? false;
  const storeReduced = useStore((s) => s.reducedMotion);
  const reduced = systemReduced || storeReduced;
  const mission = useStore(selectMission);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const inset = useStore(rightInset);
  // The beat is scripted (Demo): it exists only while the mode is Demo. Derived, not timed, so a switch to
  // Live removes it in the same render, with no exit fade (R-28: Live never shows a simulated line).
  const demo = useStore((s) => s.mode === "demo");
  const host = useRef<HTMLDivElement>(null);
  useHideOutsideDemo(host);
  const [run, setRun] = useState(0);
  const [step, setStep] = useState(-1);

  useEffect(() => useStore.subscribe((s, prev) => {
    // An executive commission has its own mobilisation sequence on the stage; the beat stays quiet then.
    if (s.mode === "demo" && s.intro === "done" && s.commission.phase === "idle" && isMissionStart(prev, s)) setRun((n) => n + 1);
  }), []);
  // Leaving Demo ends the beat for good: its pending timers are cleared, so coming back does not replay it.
  useEffect(() => { if (!demo) { setRun(0); setStep(-1); } }, [demo]);

  useEffect(() => {
    if (run === 0) return;
    setStep(reduced ? 2 : 0);
    const timers = reduced
      ? [window.setTimeout(() => setStep(-1), BEAT_HIDE_REDUCED_MS)]
      : [
          window.setTimeout(() => setStep(1), BEAT_RECEIVER_MS),
          window.setTimeout(() => setStep(2), BEAT_TEAM_MS),
          window.setTimeout(() => setStep(-1), BEAT_HIDE_MS),
        ];
    return () => timers.forEach((id) => window.clearTimeout(id));
  }, [run, reduced]);

  const team = useMemo(() => {
    const ids = new Set(mission.steps.map((s) => s.workerId));
    return workers.filter((w) => ids.has(w.id));
  }, [mission, workers]);
  const first = mission.steps[0];
  const appear = reduced ? { initial: false as const, animate: { opacity: 1 } } : { initial: { opacity: 0, y: 4 }, animate: { opacity: 1, y: 0 } };
  // Not inside AnimatePresence: outside Demo nothing is rendered, not even a fading copy.
  if (!demo) return null;

  return (
    <div ref={host} className="pointer-events-none fixed z-20 flex justify-center" style={{ left: MARGIN + RAIL_W + MARGIN, right: inset, top: TOP_BAND_BOTTOM + PODS_BAND_H + 10 }}>
      <AnimatePresence mode="wait">
        {step >= 0 && (
          <motion.section
            key={run}
            data-testid="mission-beat"
            aria-live="polite"
            initial={reduced ? false : { opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: reduced ? 0 : BEAT_FADE_MS / 1000 }}
            className="glass-strong w-[min(560px,100%)] rounded-2xl px-5 py-3"
          >
            <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-human">{t(MSG.instruction)}</div>
            <p data-testid="beat-prompt" className="m-0 mt-1 text-[15px] font-medium leading-snug text-ink [text-wrap:pretty]">{t(mission.prompt)}</p>
            {step >= 1 && first && (
              <motion.p {...appear} data-testid="beat-receiver" className="m-0 mt-2 text-[13px] font-medium text-ai">
                {t(MSG.receives, { name: actorName(first.workerId, workers, humans) })}
              </motion.p>
            )}
            {step >= 2 && (
              <motion.div {...appear} data-testid="beat-team" className="mt-1.5 flex flex-wrap items-center gap-1.5">
                {team.map((w) => <AvatarDisc key={w.id} name={w.name} kind={w.kind} look={w.look} size="xs" glow={false} />)}
                <span className="ml-1 text-xs text-ink-2">{t(MSG.mobilised, { n: team.length })}</span>
              </motion.div>
            )}
          </motion.section>
        )}
      </AnimatePresence>
    </div>
  );
}
