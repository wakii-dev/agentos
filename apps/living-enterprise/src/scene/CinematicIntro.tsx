/**
 * Plays while `store.intro` is "pending" | "playing": mounts the exterior and flies the camera along the
 * tour (src/scene/intro/tour.ts: tower → lobby → a working floor at eye level → the selected mission's own
 * moments on the store's clock → all floors at work → the overview), then flips the store to "done" and
 * the orbit rig takes over at rest. The first frame is the tower; the tour holds it while it is planned
 * and the scene is warmed (intro/warmup.ts), so nothing stalls once it moves. Reduced motion skips straight
 * to "done", except in a presentation (the rule is ui/IntroOverlay.tsx `introReducedMotion`, the overlay
 * reads the same). Replay = the UI sets "pending" again; Skip = the UI sets "done": either way the camera
 * lands on the overview and the viewer's playback speed comes back. `introClock` (intro/clock.ts) is the
 * store-free progress the overlay reads.
 */
import { useEffect, useLayoutEffect, useRef } from "react";
import * as THREE from "three";
import { useFrame, useThree } from "@react-three/fiber";
import { useStore } from "@/engine/store";
import { useIntroReducedMotion } from "@/ui/IntroOverlay";
import { IntroExterior } from "./IntroExterior";
import { DecisionMark } from "./intro/DecisionMark";
import { openFigureGate } from "./figureGate";
import { OVERVIEW_KEY } from "./introPath";
import { introClock, resetIntroClock } from "./intro/clock";
import { beginRun, endRun, landCamera, planRun, poseCamera, stepRun, type TourRun } from "./intro/runner";
import { newSettle, settled, warmScene, type Settle } from "./intro/warmup";

export { introClock };
export function useIntroProgress(): typeof introClock {
  return introClock;
}

declare global {
  interface Window {
    /**
     * Dev-only: `hold(t)` holds the tour at `t` seconds (captures, look e2e), `hold(null)` lets it run again;
     * `state()` is the tour's progress, plan and frame report (e2e/intro.spec.ts).
     */
    __livingEnterpriseIntro?: { hold(t: number | null): void; state(): IntroDebugState };
  }
}

export interface IntroDebugState {
  elapsed: number; duration: number; beat: string; warm: boolean; frames: number; maxGapMs: number; slowFrames: number; slow: { t: number; ms: number }[];
  firstFrameAt: number | null; warmAt: number | null; missionId: string | null;
  shots: { beat: string; start: number; end: number; people: string[]; at: number | null }[];
  cues: { at: number; kind: string; tMs: number }[];
  captions: { id: string; from: number; to: number }[];
  /** Where the tour comes to rest: the orbit rig's overview. */
  overview: { pos: number[]; tgt: number[] };
}

let heldAt: number | null = null;
if (import.meta.env.DEV && typeof window !== "undefined") {
  window.__livingEnterpriseIntro = {
    hold: (t) => { heldAt = t; },
    state: () => {
      const p = introClock.plan;
      return {
        elapsed: introClock.elapsed, duration: introClock.duration, beat: introClock.beat, warm: introClock.warm, frames: introClock.frames,
        maxGapMs: introClock.maxGapMs, slowFrames: introClock.slowFrames, slow: introClock.slow.map((x) => ({ ...x })), firstFrameAt: introClock.firstFrameAt, warmAt: introClock.warmAt,
        missionId: p?.missionId ?? null,
        shots: p?.shots.map((x) => ({ beat: x.beat, start: x.start, end: x.end, people: x.people, at: x.at })) ?? [],
        cues: p?.cues.map((c) => ({ ...c })) ?? [],
        captions: p?.captions.map((c) => ({ id: c.id, from: c.from, to: c.to })) ?? [],
        overview: { pos: [...OVERVIEW_KEY.pos], tgt: [...OVERVIEW_KEY.tgt] },
      };
    },
  };
}

/** Frames drawn on the opening shot before the plan and the warm-up run, so the first picture is on screen first. */
const OPENING_FRAMES = 2;

export function CinematicIntro() {
  const intro = useStore((s) => s.intro);
  const reduced = useIntroReducedMotion();
  const reducedRef = useRef(reduced);
  reducedRef.current = reduced;
  const gl = useThree((s) => s.gl);
  const scene = useThree((s) => s.scene);
  const camera = useThree((s) => s.camera) as THREE.PerspectiveCamera;
  const size = useThree((s) => s.size);
  const run = useRef<TourRun | null>(null);
  const prepared = useRef(false);
  const settle = useRef<Settle | null>(null);
  const opening = useRef(0);

  // The first picture is the tower: posed before the first frame is drawn, while the intro is about to play.
  useLayoutEffect(() => {
    if (intro !== "pending" || reduced) return;
    opening.current = 0;
    introClock.firstFrameAt = null;
    poseCamera(camera, null, 0);
  }, [intro, reduced, camera]);

  useEffect(() => {
    if (intro !== "pending") return;
    useStore.getState().setIntro(reduced ? "done" : "playing");
  }, [intro, reduced]);

  // One run per playing: begun on "playing", ended however the intro leaves it (its last frame, Skip, a presentation).
  useLayoutEffect(() => {
    if (intro !== "playing") return;
    resetIntroClock(false);
    const r = beginRun();
    run.current = r;
    prepared.current = false;
    settle.current = newSettle();
    poseCamera(camera, null, 0);
    return () => {
      endRun(r);
      run.current = null;
      // Skipped or cut short: straight to the overview, so the orbit rig takes over from its own pose.
      landCamera(camera);
      resetIntroClock(true);
    };
  }, [intro, camera]);

  useFrame((_, dt) => {
    const r = run.current;
    const s = useStore.getState();
    // The second frame on the tower starts once the first is on screen: that is when the viewer first sees it.
    if (s.intro !== "done" && !reducedRef.current && ++opening.current === 2) {
      introClock.firstFrameAt ??= performance.now();
      // The tower is on screen: the people inside may be built now, behind it (figureGate.ts).
      openFigureGate();
    }
    if (!r || s.intro !== "playing") return;
    if (reducedRef.current) { s.setIntro("done"); return; }
    // Plan off the frame loop once the opening picture is on screen; warm up once the scene has settled.
    if (!prepared.current && introClock.frames >= OPENING_FRAMES) {
      prepared.current = true;
      window.setTimeout(() => {
        if (run.current !== r) return;
        introClock.plan = planRun(r, size.width, size.height);
        introClock.duration = introClock.plan.duration;
      }, 0);
    }
    if (introClock.plan && settle.current && settled(settle.current, scene, performance.now())) {
      settle.current = null;
      void warmScene(gl, scene, camera).then(() => {
        if (run.current !== r) return;
        introClock.warm = true;
        introClock.warmAt = performance.now();
      });
    }
    const ended = stepRun(r, dt, performance.now(), heldAt);
    poseCamera(camera, r.plan, r.t);
    if (ended) s.setIntro("done");
  });

  if (intro === "done") return null;
  return <><IntroExterior /><DecisionMark /></>;
}
