/**
 * Cinematic intro overlay (meta-prompt §4; owner 2026-11-08: the tour). Phase lives in the store (`intro`):
 * the 3D scene plays the tour (scene/CinematicIntro.tsx) and flips pending → playing → done; this overlay
 * adds the letterbox bars, the small title over the tower on the first frames, the tour's few captions
 * (in the bottom bar, so they never cover the picture; words from IntroOverlay.captions.ts), a Skip
 * button, and the title card on "done". Calm: no flash, no strobe, only fades.
 * Fail-safes, because the whole chrome waits for "done": the overlay signals "done" itself when the tour
 * has run past its planned length or the scene has stopped drawing, and leaves "pending" when nothing
 * will (no WebGL ⇒ no CinematicIntro mounted ⇒ straight away; a scene that never starts ⇒ after 30 s).
 *
 * Reduced motion skips the intro, except in a presentation: the show always plays it, because it is the
 * opening of the meeting (owner, 2026-11-08). One rule, `introReducedMotion`, read here and by
 * scene/CinematicIntro.tsx through `useIntroReducedMotion`, so the camera and the overlay never disagree.
 */
import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { SkipForward } from "lucide-react";
import { useStore } from "@/engine/store";
import { t, useLocale } from "@/i18n";
import { introClock } from "@/scene/intro/clock";
import { LETTERBOX } from "@/scene/intro/moments";
import { PRODUCT } from "@/ui/labels";
import { Button } from "@/ui/common";
import { TOP_INSET } from "@/ui/shell/layout";
import { captionAt, captionLine, type CaptionLine } from "./IntroOverlay.captions";
import { useIntroCard } from "./introCard";
import { INTRO_MSG } from "./IntroOverlay.messages";

const PENDING_TIMEOUT_MS = 30_000;
/** The tour should have ended by its planned length plus this. */
const OVERRUN_S = 1.5;
/** No frame drawn on the tour for this long: the scene has stopped (a lost context), the chrome comes back. */
const STALL_MS = 15_000;
/** The small title over the tower, tour seconds. */
const TITLE_UNTIL_S = 7.5;
const CARD_MS = 3500;
const CARD_MS_SKIPPED = 2000;
const BAR = `${LETTERBOX * 100}%`;

/** The intro's one reduced-motion rule: the viewer's preference holds, except during a presentation. */
export function introReducedMotion(prefersReduced: boolean, presenting: boolean): boolean {
  return prefersReduced && !presenting;
}

/** The rule on the live inputs: the OS setting (as motion reads it), the store's copy, and the presentation. */
export function useIntroReducedMotion(): boolean {
  const media = useReducedMotion() ?? false;
  const stored = useStore((s) => s.reducedMotion);
  const presenting = useStore((s) => s.presentation.active);
  return introReducedMotion(media || stored, presenting);
}

/** What the bars say right now: the caption (null = none) and whether the title still shows. */
interface Lines { caption: CaptionLine | null; key: string; title: boolean }
const NO_LINES: Lines = { caption: null, key: "", title: true };

export function IntroOverlay() {
  useLocale();
  const phase = useStore((s) => s.intro);
  const setIntro = useStore((s) => s.setIntro);
  // During a presentation its own control bar moves the show on: a second skip control competes with it.
  const presenting = useStore((s) => s.presentation.active);
  const reduced = useIntroReducedMotion();
  const [lines, setLines] = useState<Lines>(NO_LINES);
  // The closing title card: shared, so the stage's bottom-centre pill waits for it (ui/introCard.ts). `title` is whether
  // it is wanted; the shared flag stays up until its fade-out has finished, or the pill and its hint came up under the
  // fading card (final-fix review, intro 10).
  const [title, setTitle] = useState(false);
  const setCard = useIntroCard((s) => s.set);
  const skipped = useRef(false);
  const prevPhase = useRef(phase);

  // Nothing moves "pending" on without a canvas, and a slow canvas gets a generous limit.
  useEffect(() => {
    if (phase !== "pending") return;
    if (!document.querySelector('[data-testid="office-canvas"]')) { setIntro("done"); return; }
    const id = window.setTimeout(() => {
      if (useStore.getState().intro === "pending") setIntro("done");
    }, PENDING_TIMEOUT_MS);
    return () => window.clearTimeout(id);
  }, [phase, setIntro]);

  // Own animation frames while playing: the bars' words, and the fail-safe "done".
  useEffect(() => {
    if (phase !== "playing") { setLines(NO_LINES); return; }
    skipped.current = false;
    let raf = 0;
    let last = NO_LINES;
    let frames = -1;
    let drawnAt = performance.now();
    const loop = (now: number) => {
      const plan = introClock.plan;
      const sec = introClock.elapsed;
      const c = captionAt(plan, sec);
      const caption = c && plan ? captionLine(c, plan, useStore.getState()) : null;
      const next: Lines = { caption, key: c ? `${c.id}@${c.from}` : "", title: sec < TITLE_UNTIL_S };
      if (next.caption?.text !== last.caption?.text || next.key !== last.key || next.title !== last.title) { last = next; setLines(next); }
      if (introClock.frames !== frames) { frames = introClock.frames; drawnAt = now; }
      const overrun = plan !== null && sec >= plan.duration + OVERRUN_S;
      if (overrun || now - drawnAt > STALL_MS) {
        if (useStore.getState().intro === "playing") setIntro("done");
        return;
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [phase, setIntro]);

  // Title card on the transition INTO "done"; leaving "done" (replay) takes it away again.
  useEffect(() => {
    const was = prevPhase.current;
    prevPhase.current = phase;
    if (phase !== "done") setTitle(false);
    else if (was !== "done") { setTitle(true); setCard(true); }
  }, [phase, setCard]);

  // Its timer hangs off the card alone: tied to the phase, a re-run could cancel it and never restart
  // it, leaving the card on screen for good. 3.5 s; 2 s when skipped or with reduced motion.
  useEffect(() => {
    if (!title) return;
    const id = window.setTimeout(() => setTitle(false), reduced || skipped.current ? CARD_MS_SKIPPED : CARD_MS);
    return () => window.clearTimeout(id);
  }, [title, reduced]);

  // The flag is shared: an overlay that unmounts with its card up takes it down.
  useEffect(() => () => setCard(false), [setCard]);

  const skip = () => { skipped.current = true; setIntro("done"); };
  const fade = reduced ? { duration: 0 } : { duration: 0.6 };

  return (
    <div data-testid="intro-overlay" data-phase={phase} data-reduced={reduced} aria-label={t(INTRO_MSG.overlay)} aria-live="polite" className="pointer-events-none absolute inset-0 z-30 overflow-hidden">
      <AnimatePresence>
        {phase === "playing" && (
          <motion.div key="letterbox" className="absolute inset-0" initial={reduced ? false : { opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={fade}>
            {!reduced && (
              <>
                <div aria-hidden data-testid="intro-bar-top" className="absolute inset-x-0 top-0 bg-bg" style={{ height: BAR }} />
                <div aria-hidden data-testid="intro-bar-bottom" className="absolute inset-x-0 bottom-0 bg-bg" style={{ height: BAR }} />
                <AnimatePresence>
                  {lines.title && (
                    <motion.div key="title" data-testid="intro-title" className="absolute inset-x-0 top-0 flex flex-col items-center justify-center gap-0.5" style={{ height: BAR }} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 1.2, ease: "easeOut" }}>
                      <span className="text-[11px] font-medium uppercase tracking-[0.38em] text-ink">{t(PRODUCT.title)}</span>
                      <span className="text-[11px] tracking-[0.2em] text-muted">{t(PRODUCT.context)}</span>
                    </motion.div>
                  )}
                </AnimatePresence>
                <div data-testid="intro-caption-bar" className="absolute inset-x-0 bottom-0 flex items-center justify-center px-40" style={{ height: BAR }}>
                  <AnimatePresence mode="wait">
                    {lines.caption && (
                      <motion.p key={lines.key + lines.caption.text} data-testid="intro-caption" className="m-0 truncate text-center text-base font-medium tracking-wide text-ink-2" initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.7, ease: "easeOut" }}>
                        {lines.caption.before}
                        {/* The value created, the one number of the tour: large and in the primary ink, so it reads at a glance. */}
                        {lines.caption.figure && <span data-testid="intro-caption-figure" className="px-1 align-[-0.12em] text-[30px] font-semibold leading-none tracking-normal tabular-nums text-ink">{lines.caption.figure}</span>}
                        {lines.caption.after}
                      </motion.p>
                    )}
                  </AnimatePresence>
                </div>
              </>
            )}
            {!presenting && (
              <div className="pointer-events-auto absolute bottom-0 right-6 flex items-center" style={{ height: reduced ? "4rem" : BAR }}>
                <Button size="sm" variant="ghost" onClick={skip} data-testid="skip-intro">
                  <SkipForward aria-hidden className="h-4 w-4" />
                  {t(INTRO_MSG.skip)}
                </Button>
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>
      {/* Its own presence: the shared flag goes down when this card's fade has finished, not the letterbox's. */}
      <AnimatePresence onExitComplete={() => setCard(false)}>
        {phase === "done" && title && (
          <motion.div
            key="card"
            data-testid="intro-title-card"
            className="absolute inset-x-0 flex flex-col items-center gap-2 px-8 text-center"
            style={{ top: TOP_INSET }}
            initial={reduced ? false : { opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={reduced ? { duration: 0 } : { duration: 0.8, ease: "easeOut" }}
          >
            {/* Over the ceiling band, under the header: the people stay uncovered, and the header already says the product's name. */}
            <div className="glass rounded-2xl px-6 py-2.5">
              <p className="m-0 max-w-2xl text-base font-medium tracking-wide text-ink">{t(PRODUCT.subtitle)}</p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
