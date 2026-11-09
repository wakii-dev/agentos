/**
 * The office's own daily work (Stage 5): with ~60 digital workers on the floor and one mission running,
 * the attract loop must not show a room of idle people. Workers the running mission does not use work in
 * cycles at their desks and, a few times a minute, hand a piece of work to a pod colleague (an `ambient`
 * link with a short label, drawn by the packet layer like any handoff).
 *
 *   ambientAt(tMs, actors, busy, seed?, quiet?, away?) → { states, links }
 *
 * Pure and deterministic: a function of mission time and worker ids only (seeded hash, no randomness, no
 * clock), so replay, scrubbing and reset show the same office. Guarantees, asserted in ambient.test.ts:
 *  - never touches a worker in `busy` (everyone the mission references), an OFFLINE worker or a person;
 *  - at most `AMBIENT_MAX_LINKS` links at once, and no worker in two links at once;
 *  - carries no tokens, cost or value: the projection only overlays states and links, and lists the
 *    workers it touched in `snapshot.ambientWorkerIds` so no KPI counts them as "on a mission";
 *  - gives nothing to someone `away` from their desk on office life (engine/ambientAway.ts): no desk work and no
 *    handoff for that frame, so a digital worker walking about rests rather than processes. The schedule itself is
 *    the same with or without them (slots are decided from the roster only), so office life can read it.
 * Off in Live Mode (the store does not ask for it): Live Mode never shows simulated activity.
 *
 * Quiet (R-22): when the feed has had no real work for `QUIET_MS`, the office is still. `isQuiet(feed, now)` says so,
 * and `ambientAt(..., quiet)` then returns nothing: nobody leaves a desk, no packet travels. The scene dims the zone
 * lights by the same test (scene/life).
 */
import type { Actor, ActiveLink, WorkFeed, WorkerState } from "@/domain/types";
import type { Message } from "@/i18n";
import { ambientLabel } from "./ambientLabels";

/** A new handoff may start every slot (mission ms; default playback 4× ⇒ one chance every 1.5 s real). */
export const AMBIENT_SLOT_MS = 6_000;
/** How long an ambient link stays on the floor, like a mission handoff (projection.LINK_DURATION_MS). */
export const AMBIENT_LINK_MS = 20_000;
/** At most this many at once: ceil(AMBIENT_LINK_MS / AMBIENT_SLOT_MS). */
export const AMBIENT_MAX_LINKS = Math.ceil(AMBIENT_LINK_MS / AMBIENT_SLOT_MS);
/** Share of slots that start a handoff (≈ 6 a minute at 1× playback across the floor, ≈ 24 at the default 4×). */
export const AMBIENT_LINK_CHANCE = 0.6;
/** Desk work comes in cycles of this length; each worker is busy in about this share of them. */
export const AMBIENT_WORK_CYCLE_MS = 24_000;
export const AMBIENT_WORK_SHARE = 0.55;
export const AMBIENT_SEED = "living-enterprise/ambient/v1";
/** No real work running or finished for this long ⇒ the office is quiet (R-22). */
export const QUIET_MS = 2 * 60_000;
/** Prefix of an ambient link's `stepId`: it never names a mission step. */
export const AMBIENT_STEP_PREFIX = "ambient:";

export interface AmbientFrame {
  /** Only the workers the schedule moves off their base state. */
  states: Record<string, Extract<WorkerState, "WORKING" | "COLLABORATING">>;
  links: ActiveLink[];
}

const EMPTY: AmbientFrame = { states: {}, links: [] };

/**
 * Has the office had no real work for `QUIET_MS`? Nothing queued, running or waiting (background `ambient`
 * work does not count: it is what goes quiet), and nothing finished or failed in the last two minutes.
 * A feed that was not read, or has no runs, says nothing about the office, so it is not "quiet".
 */
export function isQuiet(feed: Pick<WorkFeed, "asOf" | "items" | "missing">, now: number): boolean {
  if (feed.asOf <= 0 || feed.missing.has("runs")) return false;
  for (const it of feed.items) {
    if (it.ambient) continue;
    if (it.status !== "done" && it.status !== "failed") return false;
    if (it.finishedAt !== null && it.finishedAt > now - QUIET_MS) return false;
  }
  return true;
}

/** FNV-1a over a string: used once per plan (seed, ids), never per frame. */
function hashText(text: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 0x01000193); }
  return h >>> 0;
}

/** Integer mix of up to three numbers, as a fraction in [0, 1). Numbers only: no strings per frame. */
function unit(a: number, b: number, c = 0): number {
  let h = Math.imul(a ^ 0x9e3779b9, 0x85ebca6b) ^ b;
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35) ^ Math.imul(c + 0x27d4eb2f, 0x165667b1);
  h ^= h >>> 15; h = Math.imul(h, 0x2c1b3c6d); h ^= h >>> 12; h = Math.imul(h, 0x297a2d39); h ^= h >>> 15;
  return (h >>> 0) / 4294967296;
}

/** What each draw is for (the second argument of `unit`). */
const TAG = { pod: 1, phase: 2, work: 3, link: 4, from: 5, to: 6, label: 7, no: 8 } as const;

interface Pod { head: string; members: Actor[] }
interface Eligible { actor: Actor; id: number; phase: number }
/** One slot's decision, made once: the handoff it starts, or null. */
interface Slot { from: string; to: string; start: number; stepId: string; label: Message }

interface Plan { seed: number; pods: Pod[]; eligible: Eligible[]; slots: (Slot | null)[] }

/** Pods of eligible digital workers, in a fixed seeded order, so consecutive slots fall on different pods. */
function podsOf(actors: readonly Actor[], busy: ReadonlySet<string>, seed: number): Pod[] {
  const by = new Map<string, Actor[]>();
  for (const a of actors) {
    if (!a.supervisorId || a.baseState === "OFFLINE" || busy.has(a.id)) continue;
    const list = by.get(a.supervisorId) ?? [];
    list.push(a);
    by.set(a.supervisorId, list);
  }
  return [...by.entries()]
    .filter(([, m]) => m.length >= 2)
    .map(([head, members]) => ({ head, members, rank: unit(seed, TAG.pod, hashText(head)) }))
    .sort((a, b) => a.rank - b.rank)
    .map(({ head, members }) => ({ head, members }));
}

/** Per roster, per busy set (the projection memoises one per mission), per seed: called every frame. */
const memo = new WeakMap<readonly Actor[], WeakMap<ReadonlySet<string>, Map<string, Plan>>>();

function plan(actors: readonly Actor[], busy: ReadonlySet<string>, seedText: string): Plan {
  let byActors = memo.get(actors);
  if (!byActors) { byActors = new WeakMap(); memo.set(actors, byActors); }
  let m = byActors.get(busy);
  if (!m) { m = new Map(); byActors.set(busy, m); }
  const hit = m.get(seedText);
  if (hit) return hit;
  const seed = hashText(seedText);
  const eligible = actors
    .filter((a) => a.supervisorId && a.baseState !== "OFFLINE" && !busy.has(a.id))
    .map((actor) => { const id = hashText(actor.id); return { actor, id, phase: unit(seed, TAG.phase, id) * AMBIENT_WORK_CYCLE_MS }; });
  const out: Plan = { seed, pods: podsOf(actors, busy, seed), eligible, slots: [] };
  m.set(seedText, out);
  return out;
}

/** Slots whose handoff can still be on the floor when slot k starts. */
const OVERLAP_SLOTS = Math.ceil(AMBIENT_LINK_MS / AMBIENT_SLOT_MS);

/**
 * Slot k's handoff, decided once and for good, from earlier slots only: a slot whose sender or receiver
 * is still busy with an earlier slot's handoff when k starts is dropped for its whole life. It never
 * appears later, half-way along its route, once the earlier one has docked (Stage 5 review).
 */
function slotAt(p: Plan, k: number): Slot | null {
  for (let j = p.slots.length; j <= k; j++) p.slots.push(decide(p, j));
  return p.slots[k];
}

function decide(p: Plan, k: number): Slot | null {
  if (p.pods.length === 0 || unit(p.seed, TAG.link, k) >= AMBIENT_LINK_CHANCE) return null;
  const pod = p.pods[k % p.pods.length];
  const n = pod.members.length;
  const i = Math.floor(unit(p.seed, TAG.from, k) * n);
  const j = (i + 1 + Math.floor(unit(p.seed, TAG.to, k) * (n - 1))) % n;
  const from = pod.members[i];
  const to = pod.members[j];
  const start = k * AMBIENT_SLOT_MS;
  for (let e = Math.max(0, k - OVERLAP_SLOTS); e < k; e++) {
    const earlier = p.slots[e];
    if (!earlier || earlier.start + AMBIENT_LINK_MS <= start) continue;
    if (earlier.from === from.id || earlier.to === from.id || earlier.from === to.id || earlier.to === to.id) return null;
  }
  const label = ambientLabel(from.department ?? undefined, Math.floor(unit(p.seed, TAG.label, k) * 1000), 1000 + Math.floor(unit(p.seed, TAG.no, k) * 9000));
  return { from: from.id, to: to.id, start, stepId: `${AMBIENT_STEP_PREFIX}${k}`, label };
}

export function ambientAt(tMs: number, actors: readonly Actor[], busy: ReadonlySet<string>, seed = AMBIENT_SEED, quiet = false, away: ((id: string) => boolean) | null = null): AmbientFrame {
  if (quiet) return EMPTY;
  if (!Number.isFinite(tMs) || tMs < 0) return EMPTY;
  const p = plan(actors, busy, seed);
  if (p.eligible.length === 0) return EMPTY;
  const states: AmbientFrame["states"] = {};
  for (const e of p.eligible) {
    if (away?.(e.actor.id)) continue;
    const cycle = Math.floor((tMs + e.phase) / AMBIENT_WORK_CYCLE_MS);
    if (unit(p.seed, TAG.work, e.id + cycle * 0x9e37) < AMBIENT_WORK_SHARE) states[e.actor.id] = "WORKING";
  }
  const links: ActiveLink[] = [];
  const last = Math.floor(tMs / AMBIENT_SLOT_MS);
  const first = Math.max(0, Math.floor((tMs - AMBIENT_LINK_MS) / AMBIENT_SLOT_MS) + 1);
  for (let k = first; k <= last && links.length < AMBIENT_MAX_LINKS; k++) {
    const slot = slotAt(p, k);
    if (!slot || (away && (away(slot.from) || away(slot.to)))) continue;
    links.push({ from: slot.from, to: slot.to, stepId: slot.stepId, progress: Math.min(1, (tMs - slot.start) / AMBIENT_LINK_MS), label: slot.label, ambient: true });
    states[slot.from] = "COLLABORATING";
    states[slot.to] = "COLLABORATING";
  }
  return { states, links };
}
