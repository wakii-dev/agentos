/**
 * One floor's bookings while office life is planned (plan.ts): who is away when, who starts to get up when, who is
 * standing or walking where, which spot and which person is taken when. `fits` is every guarantee of the slice as one
 * check, so an outing that breaks any of them is never placed:
 *
 *   capacity  at most OFFICE_LIFE.maxAwayPerFloor away from their desk at any moment
 *   stagger   nobody starts to get up within OFFICE_LIFE.staggerS of anyone else on the floor
 *   person    nobody is in two places, and back at the desk they stay OFFICE_LIFE.cooldownS before leaving again
 *   spot      one person at a spot (and one visitor at a desk) at a time
 *   links     a digital worker in the office's background work (engine/ambient.ts) at the time never leaves for it
 *   clear     never within CLEAR_M of anyone else up and about: walking, standing, or a mission's or the lobby's visitor
 *
 * Positions are sampled every BIN_MS of mission time over the mission (an outing outside it is never seen).
 */
import { OFFICE_LIFE } from "@/demo/officeLife";
import { awayAt, outingPose, presentAt, type Outing } from "./outing";

/** Sampling step, mission ms (at the default playback speed, an eighth of a real second: a walker moves 0.17 m). */
export const BIN_MS = 500;
/** No two people up and about come closer than this, centre to centre (two shoulders' widths). */
export const CLEAR_M = 0.75;

type Span = readonly [number, number];
const overlaps = (a: Span, b: Span) => a[0] < b[1] && b[0] < a[1];

export class FloorBook {
  private readonly bins: number;
  private readonly away: Int16Array;
  private readonly starts: number[] = [];
  /** Per bin: everyone up and about then, as (owner, x, z). */
  private readonly where: { who: string; x: number; z: number }[][];
  private readonly persons = new Map<string, Span[]>();
  private readonly spots = new Map<string, Span[]>();

  constructor(readonly duration: number, readonly rate: number, private readonly links: ReadonlyMap<string, readonly Span[]>) {
    this.bins = Math.floor(duration / BIN_MS) + 1;
    this.away = new Int16Array(this.bins);
    this.where = Array.from({ length: this.bins }, () => []);
  }

  /** Someone else up and about (a mission walker, a lobby visitor) at mission time `t`. */
  note(who: string, t: number, x: number, z: number): void {
    const b = Math.round(t / BIN_MS);
    if (b >= 0 && b < this.bins) this.where[b].push({ who, x, z });
  }

  private range(o: Outing): [number, number] {
    const a = Math.max(0, Math.ceil(Math.max(0, o.t0) / BIN_MS));
    const b = Math.min(this.bins - 1, Math.floor(Math.min(this.duration, o.tSat) / BIN_MS));
    return [a, b];
  }

  private samples(o: Outing): { b: number; x: number; z: number }[] {
    const [a, b] = this.range(o);
    const out: { b: number; x: number; z: number }[] = [];
    for (let i = a; i <= b; i++) {
      const t = i * BIN_MS;
      if (!awayAt(o, t)) continue;
      // Settled at the spot, they are at `at`: only the walks need the pose.
      if (presentAt(o, t)) { out.push({ b: i, x: o.at[0], z: o.at[1] }); continue; }
      const p = outingPose(o, t, this.rate);
      if (p) out.push({ b: i, x: p.x, z: p.z });
    }
    return out;
  }

  /** Starts of getting up (from the desk, from the spot) that fall in the mission. */
  private startsOf(o: Outing): number[] {
    return [o.t0, o.tUp].filter((t) => Number.isFinite(t) && t >= 0 && t <= this.duration);
  }

  private window(o: Outing): Span { return [Math.max(0, o.t0), Math.min(this.duration, o.tSat)]; }

  private hostSpan(o: Outing): Span { return [o.tArrive - this.rate * 1.5, o.tUp + this.rate * 1.5]; }

  /** The first background handoff of `id` still running at or starting after `t` (its start, or `t` when one is running then). */
  nextLink(id: string, t: number): number {
    let next = Infinity;
    for (const s of this.links.get(id) ?? []) if (s[1] > t) next = Math.min(next, Math.max(s[0], t));
    return next;
  }

  /**
   * The cheap part of `fits`, before a route is looked for: is the person (and the host, and the spot) free, and no
   * background handoff of theirs, over `span` (mission ms, roughly the outing's)? `spotKey` null: the person alone.
   */
  free(worker: string, host: string | null, spotKey: string | null, span: Span): boolean {
    const cool = OFFICE_LIFE.cooldownS * this.rate;
    const mine: Span = [span[0] - cool, span[1] + cool];
    if ((this.persons.get(worker) ?? []).some((s) => overlaps(s, mine))) return false;
    if (host && (this.persons.get(host) ?? []).some((s) => overlaps(s, span))) return false;
    if (spotKey !== null && (this.spots.get(spotKey) ?? []).some((s) => overlaps(s, span))) return false;
    const win: Span = [Math.max(0, span[0]), Math.min(this.duration, span[1])];
    return ![worker, ...(host ? [host] : [])].some((id) => (this.links.get(id) ?? []).some((s) => overlaps(s, win)));
  }

  /** Is the spot free over `span`? */
  spotFree(spotKey: string, span: Span): boolean {
    return !(this.spots.get(spotKey) ?? []).some((s) => overlaps(s, span));
  }

  /** Why `o` cannot be placed (the rule it breaks), or null when it can. */
  fits(o: Outing): string | null {
    const cool = OFFICE_LIFE.cooldownS * this.rate;
    const mine: Span = [o.t0 - cool, o.tSat + cool];
    if ((this.persons.get(o.worker) ?? []).some((s) => overlaps(s, mine))) return "person";
    if (o.host) {
      const h = this.hostSpan(o);
      if ((this.persons.get(o.host) ?? []).some((s) => overlaps(s, h))) return "host";
    }
    const spotKey = o.host ? `host:${o.host}` : o.spot?.id ?? "";
    const held: Span = [o.tArrive - this.rate, o.tLeave + this.rate];
    if ((this.spots.get(spotKey) ?? []).some((s) => overlaps(s, held))) return "spot";
    const win = this.window(o);
    for (const id of o.host ? [o.worker, o.host] : [o.worker]) if ((this.links.get(id) ?? []).some((s) => overlaps(s, win))) return "links";
    const gap = OFFICE_LIFE.staggerS * this.rate;
    for (const t of this.startsOf(o)) if (this.starts.some((u) => Math.abs(u - t) < gap)) return "stagger";
    const [a, b] = this.range(o);
    for (let i = a; i <= b; i++) if (awayAt(o, i * BIN_MS) && this.away[i] + 1 > OFFICE_LIFE.maxAwayPerFloor) return "capacity";
    for (const s of this.samples(o)) {
      for (const w of this.where[s.b]) if (w.who !== o.id && Math.hypot(w.x - s.x, w.z - s.z) < CLEAR_M) return "clear";
    }
    return null;
  }

  add(o: Outing): void {
    const [a, b] = this.range(o);
    for (let i = a; i <= b; i++) if (awayAt(o, i * BIN_MS)) this.away[i]++;
    this.starts.push(...this.startsOf(o));
    for (const s of this.samples(o)) this.where[s.b].push({ who: o.id, x: s.x, z: s.z });
    const push = (m: Map<string, Span[]>, k: string, s: Span) => { const l = m.get(k) ?? []; l.push(s); m.set(k, l); };
    push(this.persons, o.worker, [o.t0, o.tSat]);
    if (o.host) push(this.persons, o.host, this.hostSpan(o));
    push(this.spots, o.host ? `host:${o.host}` : o.spot?.id ?? "", [o.tArrive - this.rate, o.tLeave + this.rate]);
  }

  remove(o: Outing): void {
    const [a, b] = this.range(o);
    for (let i = a; i <= b; i++) if (awayAt(o, i * BIN_MS)) this.away[i]--;
    for (const t of this.startsOf(o)) { const k = this.starts.indexOf(t); if (k >= 0) this.starts.splice(k, 1); }
    for (let i = a; i <= b; i++) this.where[i] = this.where[i].filter((w) => w.who !== o.id);
    const drop = (m: Map<string, Span[]>, k: string, s: Span) => m.set(k, (m.get(k) ?? []).filter((x) => x[0] !== s[0] || x[1] !== s[1]));
    drop(this.persons, o.worker, [o.t0, o.tSat]);
    if (o.host) drop(this.persons, o.host, this.hostSpan(o));
    drop(this.spots, o.host ? `host:${o.host}` : o.spot?.id ?? "", [o.tArrive - this.rate, o.tLeave + this.rate]);
  }

  /** Away from their desk per bin (for the tests and the debug handle). */
  awayCounts(): Int16Array { return this.away; }
}
