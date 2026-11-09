/**
 * The character's cue for one digital worker now, read from the store, and the frame's share-out of
 * prominent reactions (at most three on screen). The rules are pure, in figureProfile.ts; this is the glue
 * both figures (PersonFigure's rig, the procedural WorkerAvatar) call once per frame.
 */
import { selectMission, selectWorkerState, type AppState } from "@/engine/store";
import { localYawTo, workerAnchor } from "./anchors";
import { beatsOf, cueAt, NO_CUE, pickProminent, PROMINENT, type Cue, type ReactionBid } from "./figureProfile";
import { findPerson, isHuman, type Person } from "./people";

/**
 * What this person's figure shows now. People: nothing (they keep their own look and habits). A digital
 * worker in Demo, once a mission is under way: its state and its own beats in that mission. Otherwise
 * (Live, or no mission started) its state alone.
 */
export function cueNow(s: AppState, p: Person): Cue {
  if (isHuman(p)) return NO_CUE;
  const beats = s.mode === "demo" && s.playback !== "idle" ? beatsOf(selectMission(s)).get(p.id) ?? [] : [];
  return cueAt(beats, selectWorkerState(s, p.id), s.tMs, Math.max(0.25, s.speed) * 1000);
}

/** Is this cue an arm gesture (one of the three slots)? */
export const isProminent = (c: Cue): boolean => c.reaction !== null && PROMINENT.has(c.reaction);

/** This frame's bids, and the slots given out from the frame before's. */
const stage = { frame: Number.NaN, bids: [] as ReactionBid[], granted: new Set<string>() as ReadonlySet<string> };

/**
 * Bid for a slot this frame (null: nothing to play, but the frame is still counted); returns whether the
 * figure holds one, from the bids of the frame before. Whoever played last frame keeps priority.
 */
export function bidReaction(frame: number, bid: ReactionBid | null): boolean {
  if (frame !== stage.frame) {
    stage.granted = pickProminent(stage.bids, stage.granted);
    stage.bids = [];
    stage.frame = frame;
  }
  if (!bid) return false;
  stage.bids.push(bid);
  return stage.granted.has(bid.id);
}

/** The yaw from `p`'s own facing to the head of `towards` (null: nobody, or not in the roster). Cached per figure. */
export function towardsYaw(s: AppState, p: Person, towards: string | null, cache: { id: string | null; yaw: number | null }): number | null {
  if (towards !== cache.id) {
    const other = findPerson(s, towards);
    cache.id = towards;
    cache.yaw = other ? localYawTo(p, workerAnchor(other).head) : null;
  }
  return cache.yaw;
}
