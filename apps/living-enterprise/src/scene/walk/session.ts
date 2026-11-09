/**
 * One walk through the office, as plain state: the fly in, walking on one's own feet, auto-walking to
 * a colleague, the lift between floors, the glide onto a monitor, riding behind a work packet, the
 * fly out. `step` is called once per frame by the walk rig (WalkRig.tsx) with the input and a small
 * `WalkWorld` (the building's walkable, where people sit, where packets are); it returns the camera
 * pose and what changed. No three.js, no store: the whole sequence is testable with a fake world.
 */
import type { Vec3 } from "@/domain/types";
import { floorY, type FloorIndex, type Walkable } from "@/engine/levels";
import type { WalkActivity, WalkRequest } from "@/engine/walkStore";
import { buildingFlight, clonePose, eyePose, flight, flightDone, GLIDE_S, stepFlight, storeyOf, yawPitchOf, type Flight, type Pose3 } from "./flight";
import { findWalkPath, standSpot, talkPitch, type Desk } from "./path";
import { blocked, clampPitch, EYE_HEIGHT, headBob, newBody, pushOut, stepBody, type Body, type Intent } from "./physics";
import { advancePath, advanceTrip, pathWalk, planTrip, turnTowards, type PathWalk, type Trip } from "./trip";

/** How long the view stays on a colleague's monitor. */
export const SCREEN_HOLD_S = 3;
/** Riding behind a packet: this far back from it and this far above it. */
/** The eye looks a little down while walking to someone (rad). */
const WALKING_PITCH = -0.16;
const CHASE_BACK_M = 1.7;
const CHASE_UP_M = 0.45;
/** How quickly the chase camera catches up (1/s): smooth, never a cut. */
const CHASE_RATE = 4;

export type DeskOn = Desk & { floor: FloorIndex };

/** What the walk needs to know about the office, read fresh each frame. */
export interface WalkWorld {
  walkable: Walkable;
  reduced: boolean;
  /** Where the fly out lands (the executive overview). */
  overview: Pose3;
  desk(id: string): DeskOn | null;
  /** Over the shoulder onto the person's monitor; null when they are not at a desk. */
  screenPose(id: string): Pose3 | null;
  /** The key of a work packet leaving this person right now, else null. */
  packetFrom(id: string): string | null;
  /** Where the packet is (written into `out`) while it travels; false once it has docked or gone. */
  packetAt(key: string, out: Vec3): boolean;
  packetReceiver(key: string): string | null;
}

type State =
  | { k: "idle" }
  | { k: "fly"; f: Flight; out: boolean }
  | { k: "free" }
  | { k: "auto"; walk: PathWalk; face: number; pitch: number; id: string }
  | { k: "trip"; trip: Trip; then: string | null }
  | { k: "screen"; id: string; f: Flight; hold: number; stage: "in" | "hold" | "back" }
  | { k: "packet"; key: string; receiver: string | null; cam: Vec3; last: Vec3 | null; glide: Flight | null; land: { x: number; z: number; yaw: number; floor: FloorIndex } | null };

export interface StepInput {
  intent: Intent;
  look: { yaw: number; pitch: number };
  /** Any move or look input this frame (stops an auto-walk). */
  touched: boolean;
}

export interface StepResult {
  pose: Pose3;
  /** "entered" when the fly in lands, "exited" when the fly out does. */
  event: "entered" | "exited" | null;
}

const ACTIVITY: Record<State["k"], WalkActivity> = { idle: "free", fly: "free", free: "free", auto: "auto", trip: "lift", screen: "screen", packet: "packet" };

export class WalkSession {
  body: Body = newBody(0, 0, 0);
  floor: FloorIndex = 0;
  /** Eye height over the floor during a ride (the floor's y otherwise). */
  private rideY: number | null = null;
  private st: State = { k: "idle" };
  private readonly pose: Pose3 = { position: [0, 0, 0], target: [0, 0, 0] };
  private lastSeq = 0;
  /** The colleague the last auto-walk went to; cleared when the walker moves on their own. */
  arrivedAt: string | null = null;

  get kind(): State["k"] { return this.st.k; }
  get activity(): WalkActivity { return ACTIVITY[this.st.k]; }
  /** The colleague an interaction is about (screen view, followed packet's receiver, auto-walk target). */
  get focusId(): string | null {
    const s = this.st;
    if (s.k === "screen" || s.k === "auto") return s.id;
    if (s.k === "packet") return s.receiver;
    return null;
  }
  get walking(): boolean { return this.st.k !== "idle" && !(this.st.k === "fly"); }

  /** Eye position of the walker right now (on their floor, with the bob). */
  eye(reduced: boolean): Vec3 {
    const y = (this.rideY ?? floorY(this.floor)) + EYE_HEIGHT + headBob(this.body, reduced);
    return [this.body.x, y, this.body.z];
  }

  private eyePoseNow(reduced: boolean): Pose3 {
    const e = this.eye(reduced);
    return eyePose(e[0], e[1], e[2], this.body.yaw, this.body.pitch);
  }

  /** Start: from the current camera pose down to the arrival point on `floor`. */
  begin(from: Pose3, floor: FloorIndex, w: WalkWorld): void {
    const sp = w.walkable.spawn(floor);
    const at = pushOut(sp.x, sp.z, w.walkable.bounds(floor), w.walkable.obstacles(floor));
    this.body = newBody(at.x, at.z, sp.yaw);
    this.floor = floor;
    this.rideY = null;
    const to = this.eyePoseNow(true);
    this.st = { k: "fly", f: buildingFlight(clonePose(from), to, w.walkable.bounds(floor), w.reduced), out: false };
  }

  /** Back out to the overview from wherever the view is now. */
  leave(w: WalkWorld): void {
    if (this.st.k === "idle" || (this.st.k === "fly" && this.st.out)) return;
    const from = clonePose(this.pose);
    this.st = { k: "fly", f: buildingFlight(from, clonePose(w.overview), w.walkable.bounds(this.floor), w.reduced), out: true };
  }

  /** The floor the lift is taking the walker to, while in a trip. */
  get rideTo(): FloorIndex | null {
    return this.st.k === "trip" ? this.st.trip.to : null;
  }

  /**
   * The floor the camera is in right now, which the building draws in full (floors above hidden, below
   * as a shell): the walker's floor on foot, and while the camera travels (the fly, the lift ride, a
   * packet between floors) the storey it is passing, so nothing is drawn over its head and it never
   * looks into a hidden floor.
   */
  get viewFloor(): FloorIndex {
    return storeyOf(this.pose.position[1]);
  }

  /** Applies a UI request once (by `seq`). */
  request(r: WalkRequest | null, w: WalkWorld, prompt: string | null): void {
    if (!r || r.seq <= this.lastSeq) return;
    this.lastSeq = r.seq;
    const s = this.st;
    if (s.k === "idle" || (s.k === "fly" && s.out)) return;
    if (s.k === "fly") { this.lastSeq = r.seq - 1; return; } // keep it for when the fly in lands
    if (r.kind === "stop") { this.toFree(w); return; }
    if (r.kind === "floor") { if ((s.k === "free" || s.k === "auto") && r.floor !== this.floor) this.startTrip(r.floor, null, w); return; }
    if (r.kind === "walkTo") {
      // In the lift: go on to them once it arrives.
      if (s.k === "trip") { if (s.trip.phase === "ride") s.then = r.id; else this.walkTo(r.id, w); return; }
      this.walkTo(r.id, w);
      return;
    }
    const id = prompt;
    if (!id || s.k === "trip") return;
    if (r.action === "screen") {
      const to = w.screenPose(id);
      if (to) this.st = { k: "screen", id, f: flight(this.eyePoseNow(w.reduced), to, GLIDE_S, w.reduced), hold: 0, stage: "in" };
    } else if (r.action === "follow") {
      const key = w.packetFrom(id);
      if (key) {
        const e = this.eye(w.reduced);
        this.st = { k: "packet", key, receiver: w.packetReceiver(key), cam: [e[0], e[1], e[2]], last: null, glide: null, land: null };
      }
    }
  }

  private toFree(w: WalkWorld): void {
    const s = this.st;
    if (s.k === "screen" && s.stage !== "back") { s.stage = "back"; s.f = flight(clonePose(this.pose), this.eyePoseNow(w.reduced), GLIDE_S, w.reduced); return; }
    if (s.k === "trip" && s.trip.phase === "ride") return; // a lift does not stop between floors
    if (s.k !== "idle" && s.k !== "fly") this.st = { k: "free" };
  }

  private startTrip(to: FloorIndex, then: string | null, w: WalkWorld): void {
    this.st = { k: "trip", trip: planTrip(w.walkable, this.floor, to, [this.body.x, this.body.z]), then };
  }

  private walkTo(id: string, w: WalkWorld): void {
    const d = w.desk(id);
    if (!d) return;
    if (d.floor !== this.floor) { this.startTrip(d.floor, id, w); return; }
    const spot = standSpot(d, w.walkable, d.floor);
    if (!spot) return;
    const path = findWalkPath(w.walkable, d.floor, [this.body.x, this.body.z], [spot.x, spot.z]);
    if (!path) return;
    this.body.vx = 0; this.body.vz = 0;
    this.st = { k: "auto", walk: pathWalk(path), face: spot.yaw, pitch: talkPitch(d, spot.x, spot.z, EYE_HEIGHT), id };
  }

  step(dt: number, input: StepInput, w: WalkWorld): StepResult {
    const s = this.st;
    let event: StepResult["event"] = null;
    if (s.k === "idle") return { pose: this.pose, event };
    if (s.k === "fly") {
      stepFlight(s.f, dt, this.pose);
      if (flightDone(s.f)) {
        if (s.out) { this.st = { k: "idle" }; event = "exited"; }
        else {
          // Land looking exactly where the fly ended.
          const yp = yawPitchOf(s.f.to);
          this.body.yaw = yp.yaw; this.body.pitch = clampPitch(yp.pitch);
          this.st = { k: "free" }; event = "entered";
        }
      }
      return { pose: this.pose, event };
    }
    const bounds = w.walkable.bounds(this.floor);
    const obstacles = w.walkable.obstacles(this.floor);
    if (s.k === "free" || (input.touched && (s.k === "auto" || (s.k === "trip" && s.trip.phase === "to-lift")))) {
      if (s.k !== "free") this.st = { k: "free" };
      if (input.touched) this.arrivedAt = null;
      this.body.yaw += input.look.yaw;
      this.body.pitch = clampPitch(this.body.pitch + input.look.pitch);
      stepBody(this.body, input.intent, dt, bounds, obstacles);
      eyePose(...this.eye(w.reduced), this.body.yaw, this.body.pitch, this.pose);
      return { pose: this.pose, event };
    }
    if (s.k === "auto") {
      const before = [this.body.x, this.body.z];
      const p = advancePath(s.walk, dt);
      this.body.x = p.x; this.body.z = p.z;
      this.body.walked += Math.hypot(p.x - before[0], p.z - before[1]);
      this.body.vx = dt > 0 ? (p.x - before[0]) / dt : 0;
      this.body.vz = dt > 0 ? (p.z - before[1]) / dt : 0;
      this.body.yaw = turnTowards(this.body.yaw, s.walk.done ? s.face : p.heading, dt);
      // A little down while walking; arrived, down to where the seated colleague's head sits a little over the centre of the
      // view (path.talkPitch), so the prompt under the reticle reads on their desk, not on their face.
      this.body.pitch += ((s.walk.done ? s.pitch : WALKING_PITCH) - this.body.pitch) * Math.min(1, dt * 3);
      if (s.walk.done && Math.abs(this.body.yaw - s.face) < 1e-3 && Math.abs(this.body.pitch - s.pitch) < 2e-3) { this.body.vx = 0; this.body.vz = 0; this.arrivedAt = s.id; this.st = { k: "free" }; }
    } else if (s.k === "trip") {
      const r = advanceTrip(s.trip, dt, this.body.yaw, w.reduced);
      this.body.x = r.x; this.body.z = r.z; this.body.yaw = r.yaw;
      this.body.vx = 0; this.body.vz = 0;
      this.rideY = s.trip.phase === "ride" ? r.floorY : null;
      if (s.trip.phase === "done") {
        this.floor = s.trip.to;
        this.rideY = null;
        const then = s.then;
        this.st = { k: "free" };
        if (then) this.walkTo(then, w);
      }
    } else if (s.k === "screen") {
      stepFlight(s.f, dt, this.pose);
      if (s.stage === "in" && flightDone(s.f)) s.stage = "hold";
      else if (s.stage === "hold") { s.hold += dt; if (s.hold >= SCREEN_HOLD_S) this.toFree(w); }
      else if (s.stage === "back" && flightDone(s.f)) this.st = { k: "free" };
      return { pose: this.pose, event };
    } else if (s.k === "packet") {
      this.stepPacket(s, dt, w);
      return { pose: this.pose, event };
    }
    eyePose(...this.eye(w.reduced), this.body.yaw, this.body.pitch, this.pose);
    return { pose: this.pose, event };
  }

  private stepPacket(s: Extract<State, { k: "packet" }>, dt: number, w: WalkWorld): void {
    if (s.glide) {
      stepFlight(s.glide, dt, this.pose);
      if (flightDone(s.glide)) {
        if (s.land) { this.body.x = s.land.x; this.body.z = s.land.z; this.body.yaw = s.land.yaw; this.floor = s.land.floor; }
        const yp = yawPitchOf(this.pose);
        this.body.yaw = yp.yaw; this.body.pitch = clampPitch(yp.pitch);
        this.body.vx = 0; this.body.vz = 0;
        this.st = { k: "free" };
      }
      return;
    }
    const pt: Vec3 = [0, 0, 0];
    if (!w.reduced && w.packetAt(s.key, pt)) {
      const last = s.last ?? [s.cam[0], s.cam[1] - CHASE_UP_M, s.cam[2]];
      let dx = pt[0] - last[0];
      let dy = pt[1] - last[1];
      let dz = pt[2] - last[2];
      const l = Math.hypot(dx, dy, dz);
      if (l > 1e-4) { dx /= l; dy /= l; dz /= l; } else { dx = 0; dy = 0; dz = 1; }
      // Behind the packet along its motion; up a little, less when it rises or falls through the atrium.
      const want: Vec3 = [pt[0] - dx * CHASE_BACK_M, pt[1] - dy * CHASE_BACK_M + CHASE_UP_M, pt[2] - dz * CHASE_BACK_M];
      const k = 1 - Math.exp(-dt * CHASE_RATE);
      for (let i = 0; i < 3; i++) s.cam[i] += (want[i] - s.cam[i]) * k;
      s.last = pt;
      this.pose.position[0] = s.cam[0]; this.pose.position[1] = s.cam[1]; this.pose.position[2] = s.cam[2];
      this.pose.target[0] = pt[0]; this.pose.target[1] = pt[1]; this.pose.target[2] = pt[2];
      return;
    }
    // Docked (or no travel under reduced motion): step out beside the receiver.
    const d = s.receiver ? w.desk(s.receiver) : null;
    const spot = d ? standSpot(d, w.walkable, d.floor) : null;
    if (d && spot) {
      s.land = { ...spot, floor: d.floor };
      const to = eyePose(spot.x, floorY(d.floor) + EYE_HEIGHT, spot.z, spot.yaw, talkPitch(d, spot.x, spot.z, EYE_HEIGHT));
      s.glide = flight(clonePose(this.pose), to, GLIDE_S, w.reduced);
    } else {
      s.glide = flight(clonePose(this.pose), this.eyePoseNow(w.reduced), GLIDE_S, w.reduced);
    }
    if (w.reduced) this.stepPacket(s, 0, w);
  }

  /** The walker is standing inside something (DEV check for the browser lane). */
  inObstacle(w: Walkable): boolean {
    return blocked(this.body.x, this.body.z, w.bounds(this.floor), w.obstacles(this.floor), 0.29);
  }
}
