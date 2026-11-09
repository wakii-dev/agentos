/**
 * The intro tour's progress as a store-free ref: the scene writes it every frame (CinematicIntro), the
 * overlay reads it on its own animation frames for the captions and its fail-safes (ui/IntroOverlay.tsx).
 * Nothing in here is React state: a frame never re-renders the page.
 */
import type { Beat, TourPlan } from "./tour";
import { TOUR_MAX_S } from "./tour";

export interface IntroClock {
  /** Tour seconds played. */
  elapsed: number;
  /** The plan's length once planned (the longest a tour may be until then). */
  duration: number;
  progress: number;
  beat: Beat;
  /** The plan of the tour playing, null until it is made. */
  plan: TourPlan | null;
  /** Materials, textures and buffers are ready: the tour moves only from then on. */
  warm: boolean;
  /** Frames drawn since the intro began playing; the overlay's stall guard watches it. */
  frames: number;
  /** Longest gap between two frames while the tour moved (ms), and how many gaps were over 50 ms. */
  maxGapMs: number;
  slowFrames: number;
  /** The slow gaps: tour second and length (ms), the first few. */
  slow: { t: number; ms: number }[];
  /** performance.now() once the tour's first picture (the tower) is on screen, and of the moment the warm-up finished. */
  firstFrameAt: number | null;
  warmAt: number | null;
}

export const introClock: IntroClock = {
  elapsed: 0, duration: TOUR_MAX_S, progress: 0, beat: "tower", plan: null, warm: false,
  frames: 0, maxGapMs: 0, slowFrames: 0, slow: [], firstFrameAt: null, warmAt: null,
};

/**
 * A new playing (`done` false) starts a fresh frame report, keeping the moment its first picture was seen
 * (drawn while it was about to play); the end (`done` true) keeps the report of the playing that ended.
 */
export function resetIntroClock(done: boolean): void {
  Object.assign(introClock, {
    elapsed: 0, duration: introClock.plan?.duration ?? TOUR_MAX_S, progress: done ? 1 : 0, beat: done ? "overview" : "tower", warm: false,
  });
  if (!done) Object.assign(introClock, { frames: 0, maxGapMs: 0, slowFrames: 0, slow: [], warmAt: null });
  if (!done) introClock.plan = null;
}
