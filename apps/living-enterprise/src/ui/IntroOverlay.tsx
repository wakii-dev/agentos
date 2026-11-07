/**
 * Cinematic intro overlay (meta-prompt §4). Phase lives in the store (`intro`): the 3D scene drives
 * the ~18 s camera path and flips pending → playing → done; this overlay adds letterbox bars, timed
 * captions, a facade pass-through flash (~10–12 s), a Skip button, and the title card on "done".
 * Fail-safes, because the whole chrome waits for "done": the overlay signals "done" itself at 18.5 s
 * if the scene never does, and leaves "pending" when nothing will (no WebGL ⇒ no CinematicIntro
 * mounted ⇒ straight away; a scene that never starts ⇒ after 30 s).
 */
import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { SkipForward } from "lucide-react";
import { useStore } from "@/engine/store";
import { defineMessages, t, useLocale, type Message } from "@/i18n";
import { PRODUCT } from "@/ui/labels";
import { Button } from "@/ui/common";

const MSG = defineMessages({
  overlay: { vi: "Đoạn mở đầu", en: "Intro sequence" },
  skip: { vi: "Bỏ qua intro", en: "Skip intro" },
  cap1: { vi: "Trụ sở số của doanh nghiệp", en: "Your digital headquarters" },
  cap2: { vi: "Bước vào bên trong", en: "Step inside" },
  cap3: { vi: "Đồng nghiệp số đang làm việc", en: "Your digital colleagues at work" },
});

const CAPTIONS: { from: number; to: number; msg: Message }[] = [
  { from: 0, to: 6, msg: MSG.cap1 },
  { from: 6, to: 12, msg: MSG.cap2 },
  { from: 12, to: 17, msg: MSG.cap3 },
];
export const INTRO_SECONDS = 18;
const FALLBACK_DONE_SECONDS = 18.5;
const PENDING_TIMEOUT_MS = 30_000;
const FLASH_FROM = 10;
const FLASH_TO = 12;
const CARD_MS = 3500;
const CARD_MS_SKIPPED = 2000;

function captionAt(sec: number): number {
  return CAPTIONS.findIndex((c) => sec >= c.from && sec < c.to);
}

/** Bell-shaped white flash between FLASH_FROM and FLASH_TO (peak 0.85 at the midpoint). */
export function flashOpacity(sec: number): number {
  if (sec < FLASH_FROM || sec > FLASH_TO) return 0;
  const x = (sec - FLASH_FROM) / (FLASH_TO - FLASH_FROM);
  return Math.sin(x * Math.PI) * 0.85;
}

export function IntroOverlay() {
  useLocale();
  const phase = useStore((s) => s.intro);
  const setIntro = useStore((s) => s.setIntro);
  const storeReduced = useStore((s) => s.reducedMotion);
  // During a presentation its own control bar moves the show on: a second skip control competes with it.
  const presenting = useStore((s) => s.presentation.active);
  const reduced = (useReducedMotion() ?? false) || storeReduced;
  const [caption, setCaption] = useState(-1);
  const [card, setCard] = useState(false);
  const skipped = useRef(false);
  const flashRef = useRef<HTMLDivElement>(null);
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

  // Own rAF timer while playing: captions, flash, and the fail-safe "done".
  useEffect(() => {
    if (phase !== "playing") { setCaption(-1); return; }
    skipped.current = false;
    const start = performance.now();
    let raf = 0;
    let lastIdx = -2;
    const loop = (now: number) => {
      const sec = (now - start) / 1000;
      const idx = captionAt(sec);
      if (idx !== lastIdx) { lastIdx = idx; setCaption(idx); }
      if (flashRef.current) flashRef.current.style.opacity = String(reduced ? 0 : flashOpacity(sec));
      if (sec >= FALLBACK_DONE_SECONDS) {
        if (useStore.getState().intro === "playing") setIntro("done");
        return;
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [phase, reduced, setIntro]);

  // Title card on the transition INTO "done"; leaving "done" (replay) takes it away again.
  useEffect(() => {
    const was = prevPhase.current;
    prevPhase.current = phase;
    if (phase !== "done") setCard(false);
    else if (was !== "done") setCard(true);
  }, [phase]);

  // Its timer hangs off the card alone: tied to the phase, a re-run could cancel it and never restart
  // it, leaving the card on screen for good. 3.5 s; 2 s when skipped or with reduced motion.
  useEffect(() => {
    if (!card) return;
    const id = window.setTimeout(() => setCard(false), reduced || skipped.current ? CARD_MS_SKIPPED : CARD_MS);
    return () => window.clearTimeout(id);
  }, [card, reduced]);

  const skip = () => { skipped.current = true; setIntro("done"); };
  const fade = reduced ? { duration: 0 } : { duration: 0.6 };

  return (
    <div data-testid="intro-overlay" data-phase={phase} aria-label={t(MSG.overlay)} aria-live="polite" className="pointer-events-none absolute inset-0 z-30 overflow-hidden">
      <AnimatePresence>
        {phase === "playing" && (
          <motion.div key="letterbox" className="absolute inset-0" initial={reduced ? false : { opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={fade}>
            {!reduced && (
              <>
                <div aria-hidden className="absolute inset-x-0 top-0 h-[10%] bg-bg" />
                <div aria-hidden className="absolute inset-x-0 bottom-0 h-[10%] bg-bg" />
                <div ref={flashRef} aria-hidden className="absolute inset-0 bg-ink" style={{ opacity: 0 }} />
                <div className="absolute inset-x-0 bottom-[14%] flex justify-center px-8">
                  {caption >= 0 && (
                    <p key={caption} className="m-0 text-center text-2xl font-medium tracking-wide text-ink drop-shadow-lg animate-rise" data-testid="intro-caption">
                      {t(CAPTIONS[caption].msg)}
                    </p>
                  )}
                </div>
              </>
            )}
            {!presenting && (
              <div className="pointer-events-auto absolute bottom-[12%] right-6">
                <Button size="sm" variant="outline" onClick={skip} data-testid="skip-intro" className="glass">
                  <SkipForward aria-hidden className="h-4 w-4" />
                  {t(MSG.skip)}
                </Button>
              </div>
            )}
          </motion.div>
        )}
        {phase === "done" && card && (
          <motion.div
            key="card"
            data-testid="intro-title-card"
            className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-bg/70 px-8 text-center"
            initial={reduced ? false : { opacity: 0, scale: 0.985 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0 }}
            transition={reduced ? { duration: 0 } : { duration: 0.8, ease: "easeOut" }}
          >
            <h2 className="m-0 text-3xl font-semibold tracking-[0.2em] text-ink">{t(PRODUCT.title)}</h2>
            <p className="m-0 max-w-xl text-base text-ink-2">{t(PRODUCT.subtitle)}</p>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
