/**
 * Realtime state store (zustand) — the single writer for everything the scene and the UI render.
 *
 *   Platform events / scripted mission ──► adapter ──► this store ──► projection ──► 3D + UI
 *
 * The 3D scene reads continuous values (tMs, link progress) with `useStore.getState()` inside
 * useFrame (no React re-render); panels subscribe to discrete slices with selectors.
 * Mission playback is deterministic: state = projectMission(mission, tMs).
 */
import { create } from "zustand";
import { subscribeWithSelector } from "zustand/middleware";
import type { Actor, Department, HumanColleague, Mission, MissionSnapshot, Worker, WorkerState, DepartmentId } from "@/domain/types";
import { projectMission, validateMission } from "./projection";
import type { CameraPreset } from "./presets";
import { DISPLAY_PRESETS, loadDisplay, presetOf, saveDisplay, type DisplayOptions, type DisplayPreset } from "./display";
import { loadQuality, saveQuality } from "./quality";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_LOBBY_STAFF } from "@/demo/lobby";
import { DEMO_NAMED_PEOPLE } from "@/demo/namedPeople";
import { DEPARTMENTS } from "@/demo/departments";
import { DEMO_MISSIONS } from "@/demo/missions";
import { createRound3Slice, type Round3Slice } from "./storeRound3";

export type Mode = "demo" | "live";
export type IntroPhase = "pending" | "playing" | "done";
export type View =
  | "office" | "colleagues" | "mission" | "collaboration" | "performance"
  | "economy" | "tokens" | "time-travel" | "settings";
export const VIEWS: readonly View[] = [
  "office", "colleagues", "mission", "collaboration", "performance", "economy", "tokens", "time-travel", "settings",
];
export type PlaybackStatus = "idle" | "running" | "paused" | "finished";
export type Quality = "auto" | "smooth" | "high" | "balanced" | "low";
export const SPEEDS = [1, 2, 4, 8, 16] as const;
export const DEFAULT_SPEED = 4;

export interface LiveStatus {
  state: "disconnected" | "connecting" | "connected" | "error";
  message?: string;
  /** Last time the adapter received data (ms epoch). */
  lastEventAt?: number;
}

/** Tenant-level measured numbers from GET /metrics/value/summary (Live Mode only). */
export interface LiveSummary {
  window: { from: string; to: string };
  costUsd: number;
  inputTokens: number;
  outputTokens: number;
  /** The platform returns null when a value cannot be computed yet — rendered as N/A, never 0. */
  hoursSaved: number | null;
  valueUsd: number | null;
  netValueUsd: number | null;
  roiRatio: number | null;
}

export interface CameraRequest {
  preset: CameraPreset;
  /** Monotonic counter — the rig tweens whenever it changes, even to the same preset. */
  seq: number;
  workerId?: string;
  department?: DepartmentId;
}

/**
 * Executive God Mode: the executive gives a mission on the stage and the AI coordinator mobilises the
 * team. `briefing` (the instruction is read) → `planning` (the coordinator decomposes it, step 1 of the
 * script) → `mobilizing` (each digital worker is called, `workerIds` fills in that order) → `running`
 * (the office works, the executive watches) → `done`. Anything that is not an executive commission
 * (attract loop, scrubbing back, reset, another mission) puts it back to `idle`.
 */
export type CommissionPhase = "idle" | "briefing" | "planning" | "mobilizing" | "running" | "done";
export const COMMISSION_PHASES: readonly CommissionPhase[] = ["idle", "briefing", "planning", "mobilizing", "running", "done"];

export interface Commission {
  phase: CommissionPhase;
  /** The executive's words, as typed or spoken (the script's prompt when a template was used). */
  prompt: string;
  /** Digital workers called so far, in roll-call order. */
  workerIds: string[];
  /** Wall clock (ms epoch) when the executive gave the mission; null when idle. */
  startedAt: number | null;
}

export const IDLE_COMMISSION: Commission = { phase: "idle", prompt: "", workerIds: [], startedAt: null };

/**
 * The stage command bar. `draft` is text another writer (the show) puts in it, empty for the selected
 * scenario's words; `seq` says it changed. `heldPlayback`: opening the bar under the attract loop holds
 * the office (one scenario at a time: the composer is not written over a running demo); it remembers
 * the playback it paused from, so closing without giving a mission resumes the loop. Null otherwise.
 */
/**
 * What the bar is opened for (owner 2026-11-08, fewer features on the main screen): "work" from the pill, `/` and
 * every give-work entry; "ask" only from the "Thêm" menu (Ask-and-fly is a secondary feature). Live Mode only asks.
 */
export type CommandFace = "work" | "ask";
export interface CommandBar { open: boolean; draft: string; seq: number; heldPlayback: PlaybackStatus | null; face: CommandFace }

/** Round 3 slices (engine/storeRound3.ts) are part of the one store: feed, X-Ray, Ask, day, What-If, split, proposals, assumptions. */
export interface AppState extends Round3Slice {
  mode: Mode;
  intro: IntroPhase;
  view: View;
  quality: Quality;
  reducedMotion: boolean;
  workers: Worker[];
  /** Human colleagues on the floor. Kept apart from `workers` so digital KPIs never include them. Empty in Live Mode. */
  humans: HumanColleague[];
  /** Named people on the floor (demo/namedPeople.ts): in the scene and the walk, never on a roster or in a count. Empty in Live Mode. */
  namedPeople: readonly HumanColleague[];
  departments: Department[];
  missions: Mission[];
  missionId: string;
  playback: PlaybackStatus;
  tMs: number;
  speed: number;
  snapshot: MissionSnapshot;
  /** Live-mode worker states (adapter-fed); demo mode derives from the snapshot. */
  liveStates: Record<string, WorkerState>;
  live: LiveStatus;
  liveSummary: LiveSummary | null;
  selectedWorkerId: string | null;
  hoveredWorkerId: string | null;
  focusedDepartment: DepartmentId | null;
  /** Contextual panel over the full-bleed stage. Layout contract: shell renders it, the camera rig frames around it. */
  panelOpen: boolean;
  /** Approval steps the executive has approved in this playback; an executive-run mission waits at the others. */
  approvalsGranted: string[];
  camera: CameraRequest;
  /** Executive God Mode (owned by the command slice; shell and scene read it). */
  commission: Commission;
  commandBar: CommandBar;
  presentation: { active: boolean; scene: number };
  /**
   * Demo attract loop: after the intro the office runs the scripted missions back to back so the
   * workforce is visibly at work the moment the app opens. Any transport action by the user
   * (start / pause / resume / reset / seek / select mission) hands control over and clears it.
   */
  autoPilot: boolean;
  /** Mirror of `display.workFlow` kept for the scene's readers (packets, streams). Name tags read `display.names`. */
  showLinks: boolean;
  /** What the visitor wants on screen (owner 2026-11-07: calm by default, details on demand). */
  display: DisplayOptions;
  displayPreset: DisplayPreset | "custom";
  bloom: boolean;

  // actions
  setMode(mode: Mode): void;
  setIntro(phase: IntroPhase): void;
  setView(view: View): void;
  setQuality(q: Quality): void;
  setReducedMotion(v: boolean): void;
  selectMission(id: string): void;
  startMission(id?: string): void;
  pause(): void;
  resume(): void;
  reset(): void;
  seek(tMs: number): void;
  setSpeed(speed: number): void;
  tick(dtRealMs: number): void;
  selectWorker(id: string | null): void;
  hoverWorker(id: string | null): void;
  focusWorker(id: string): void;
  /** The camera goes to this person and stays on them; no profile opens (the figure menu's "Theo dõi"). */
  followWorker(id: string): void;
  focusDepartment(id: DepartmentId | null): void;
  setCameraPreset(preset: CameraPreset): void;
  setPresentation(p: { active: boolean; scene: number }): void;
  setPanelOpen(open: boolean): void;
  /**
   * The executive gives a mission from the stage: same transition as startMission, plus the commission
   * enters `briefing`, the camera follows the workflow, the panel closes and the attract loop stops.
   */
  giveMission(missionId: string, prompt: string): void;
  /** Forward only, one phase at a time or further; never back, never from idle. */
  advanceCommission(phase: CommissionPhase): void;
  /** Roll call: the coordinator calls one digital worker (while `mobilizing`). */
  summonWorker(id: string): void;
  /** Opens the bar (face "work" unless asked); under the attract loop it also holds the office (see CommandBar.heldPlayback). */
  openCommandBar(draft?: string, face?: CommandFace): void;
  /** Closes the bar; a held attract loop resumes where it stood. */
  closeCommandBar(): void;
  grantApproval(stepId: string): void;
  setAutoPilot(v: boolean): void;
  /** Autopilot step: start the selected mission when idle, or move on to the next one when finished. */
  autoAdvance(): void;
  setLive(status: LiveStatus, workers?: Worker[], states?: Record<string, WorkerState>): void;
  setLiveSummary(summary: LiveSummary | null): void;
  toggle(key: "showLinks" | "bloom"): void;
  setDisplayPreset(preset: DisplayPreset): void;
  setDisplay(patch: Partial<DisplayOptions>): void;
}

/** Latest playable time in (from, to]: just before the first approval decision not yet granted. */
export function holdAtApproval(m: Mission, from: number, to: number, granted: readonly string[]): number {
  for (const ev of m.events) {
    if (ev.t > to) break;
    if (ev.t > from && ev.type === "approval.decided" && !granted.includes(ev.stepId)) return Math.max(from, ev.t - 1);
  }
  return to;
}

let actorsMemo: { workers: Worker[]; humans: HumanColleague[]; actors: Actor[] } | null = null;
/** Everyone with a desk, the same array while the roster is unchanged (the ambient schedule memoises on it). */
function actorsOf(s: Pick<AppState, "workers" | "humans">): Actor[] {
  if (!actorsMemo || actorsMemo.workers !== s.workers || actorsMemo.humans !== s.humans) {
    actorsMemo = { workers: s.workers, humans: s.humans, actors: [...s.workers, ...s.humans] };
  }
  return actorsMemo.actors;
}

/**
 * The one projection call. Scripted activity is Demo Mode only: the office's background work
 * (src/engine/ambient.ts) and the mission's handoffs (`links`, drawn as packets and bubbles) are left
 * out in Live Mode, which never shows simulated activity.
 */
function project(s: Pick<AppState, "workers" | "humans" | "mode">, m: Mission, tMs: number): MissionSnapshot {
  const snap = projectMission(m, actorsOf(s), tMs, { ambient: s.mode === "demo" });
  return s.mode === "demo" || snap.links.length === 0 ? snap : { ...snap, links: [] };
}

function missionById(missions: Mission[], id: string): Mission {
  const m = missions.find((x) => x.id === id);
  if (!m) throw new Error(`store: unknown mission "${id}"`);
  return m;
}

/** Whether `next` is a legal move of the commission machine: strictly forward, and never out of idle. */
export function canAdvanceCommission(current: CommissionPhase, next: CommissionPhase): boolean {
  if (current === "idle" || next === "idle") return false;
  return COMMISSION_PHASES.indexOf(next) > COMMISSION_PHASES.indexOf(current);
}

/** The people on the floor in Demo Mode: the team leads, and the front desk at reception (demo/lobby.ts; she leads no pod). */
const DEMO_ON_FLOOR: HumanColleague[] = [...DEMO_HUMANS, ...DEMO_LOBBY_STAFF];
const DEMO_ACTORS: readonly Actor[] = [...DEMO_WORKERS, ...DEMO_ON_FLOOR];
for (const m of DEMO_MISSIONS) validateMission(m, DEMO_ACTORS);

const firstMission = DEMO_MISSIONS[0];
if (!firstMission) throw new Error("store: DEMO_MISSIONS is empty — the demo needs at least one scripted mission");

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/** The visitor's last display choice (localStorage), the calm "watch" preset the first time. */
const INITIAL_DISPLAY = loadDisplay();

/** One write for the display choice: the mirrors follow, and the choice is kept for the next visit. */
function displayPatch(display: DisplayOptions, displayPreset: DisplayPreset | "custom"): Partial<AppState> {
  const preset = displayPreset === "custom" ? presetOf(display) : displayPreset;
  saveDisplay({ display, preset });
  return { display, displayPreset: preset, showLinks: display.workFlow };
}

export const useStore = create<AppState>()(subscribeWithSelector((set, get) => ({
  mode: "demo",
  intro: "pending",
  view: "office",
  quality: loadQuality(),
  reducedMotion: prefersReducedMotion(),
  workers: DEMO_WORKERS,
  humans: DEMO_ON_FLOOR,
  namedPeople: DEMO_NAMED_PEOPLE,
  departments: DEPARTMENTS,
  missions: DEMO_MISSIONS,
  missionId: firstMission.id,
  playback: "idle",
  tMs: 0,
  speed: DEFAULT_SPEED,
  snapshot: projectMission(firstMission, actorsOf({ workers: DEMO_WORKERS, humans: DEMO_ON_FLOOR }), 0, { ambient: true }),
  liveStates: {},
  live: { state: "disconnected" },
  liveSummary: null,
  selectedWorkerId: null,
  hoveredWorkerId: null,
  focusedDepartment: null,
  panelOpen: false,
  approvalsGranted: [],
  camera: { preset: "executive-overview", seq: 0 },
  commission: IDLE_COMMISSION,
  commandBar: { open: false, draft: "", seq: 0, heldPlayback: null, face: "work" },
  presentation: { active: false, scene: 0 },
  autoPilot: true,
  // Owner (2026-11-07): the work flow between colleagues is on by default (every preset shows it).
  showLinks: INITIAL_DISPLAY.display.workFlow,
  display: INITIAL_DISPLAY.display,
  displayPreset: INITIAL_DISPLAY.preset,
  bloom: true,

  setMode: (mode) => set((s) => {
    const humans = mode === "live" ? [] : DEMO_ON_FLOOR;
    const namedPeople = mode === "live" ? [] : DEMO_NAMED_PEOPLE;
    const next = { workers: s.workers, humans, mode };
    const m = missionById(s.missions, s.missionId);
    // Live Mode stops the scripted playback where it is: back to the start, nothing in flight, no
    // packets or handoff bubbles left over from the demo (the projection drops them in Live Mode too).
    if (mode === "live") {
      return { mode, humans, namedPeople, playback: "idle" as const, tMs: 0, approvalsGranted: [], commission: IDLE_COMMISSION, snapshot: project(next, m, 0), liveFeed: null };
    }
    // Re-project so the office's background work comes back with Demo Mode.
    return { mode, humans, namedPeople, snapshot: project(next, m, s.tMs) };
  }),
  setIntro: (intro) => {
    // A replay of the intro takes the stage from the day replay and walk mode first (storeRound3.leaveForShow).
    if (intro === "pending") get().leaveForShow();
    set({ intro });
  },
  setView: (view) => set({ view }),
  setQuality: (quality) => { saveQuality(quality); set({ quality }); },
  setReducedMotion: (reducedMotion) => set({ reducedMotion }),

  selectMission: (id) => {
    const { missions } = get();
    const m = missionById(missions, id);
    set({ missionId: id, playback: "idle", tMs: 0, approvalsGranted: [], snapshot: project(get(), m, 0), autoPilot: false, commission: IDLE_COMMISSION });
  },
  startMission: (id) => {
    const s = get();
    const missionId = id ?? s.missionId;
    const m = missionById(s.missions, missionId);
    set({ missionId, playback: "running", tMs: 0, approvalsGranted: [], snapshot: project(s, m, 0), autoPilot: false, commission: IDLE_COMMISSION });
  },
  pause: () => { if (get().playback === "running") set({ playback: "paused", autoPilot: false }); },
  resume: () => {
    const s = get();
    if (s.playback === "paused") set({ playback: "running", autoPilot: false });
    else if (s.playback === "idle" || s.playback === "finished") s.startMission();
  },
  reset: () => {
    const s = get();
    const m = missionById(s.missions, s.missionId);
    set({ playback: "idle", tMs: 0, approvalsGranted: [], snapshot: project(s, m, 0), autoPilot: false, commission: IDLE_COMMISSION });
  },
  seek: (tMs) => {
    const s = get();
    const m = missionById(s.missions, s.missionId);
    const t = Math.max(0, Math.min(m.durationMs, tMs));
    const playback: PlaybackStatus = t >= m.durationMs ? "finished" : s.playback === "running" ? "running" : "paused";
    // Scrubbing into the past leaves the commission: the recorded phases show, the mobilisation never replays.
    // Forward is how the show reaches its moments, and how a commission is skipped ahead: it stays.
    const commission = t < s.tMs ? IDLE_COMMISSION : s.commission.phase !== "idle" && playback === "finished" ? { ...s.commission, phase: "done" as const } : s.commission;
    set({ tMs: t, playback, snapshot: project(s, m, t), autoPilot: false, commission });
  },
  setSpeed: (speed) => set({ speed }),
  tick: (dtRealMs) => {
    const s = get();
    if (s.playback !== "running") return;
    const m = missionById(s.missions, s.missionId);
    let t = Math.min(m.durationMs, s.tMs + dtRealMs * s.speed);
    // Human-in-the-loop: a mission the executive runs waits at its approval gate until they approve.
    // The attract loop and Presentation Mode play the script through. Scrubbing (seek) is not held.
    if (!s.autoPilot && !s.presentation.active) t = holdAtApproval(m, s.tMs, t, s.approvalsGranted);
    const finished = t >= m.durationMs;
    const commission = finished && canAdvanceCommission(s.commission.phase, "done") ? { ...s.commission, phase: "done" as const } : s.commission;
    set({ tMs: t, playback: finished ? "finished" : "running", snapshot: project(s, m, t), commission });
  },

  selectWorker: (id) => set({ selectedWorkerId: id }),
  hoverWorker: (id) => set({ hoveredWorkerId: id }),
  // A named person opens their card only: the close-up shot is for someone at a desk.
  focusWorker: (id) => set((s) => (s.namedPeople.some((p) => p.id === id) ? { selectedWorkerId: id } : { selectedWorkerId: id, camera: { preset: "worker-closeup" as const, seq: s.camera.seq + 1, workerId: id } })),
  followWorker: (id) => set((s) => ({ camera: { preset: "worker-closeup", seq: s.camera.seq + 1, workerId: id } })),
  focusDepartment: (id) => set((s) => ({
    focusedDepartment: id,
    camera: id ? { preset: "isometric", seq: s.camera.seq + 1, department: id } : { preset: "executive-overview", seq: s.camera.seq + 1 },
  })),
  setCameraPreset: (preset) => set((s) => ({
    camera: { preset, seq: s.camera.seq + 1, workerId: preset === "worker-closeup" ? (s.selectedWorkerId && !s.namedPeople.some((p) => p.id === s.selectedWorkerId) ? s.selectedWorkerId : s.workers[0]?.id) : undefined },
  })),
  setPresentation: (presentation) => {
    if (presentation.active && !get().presentation.active) get().leaveForShow();
    set({ presentation });
  },
  setPanelOpen: (panelOpen) => set({ panelOpen }),
  giveMission: (missionId, prompt) => {
    const s = get();
    const m = missionById(s.missions, missionId);
    set({
      missionId, playback: "running", tMs: 0, approvalsGranted: [], snapshot: project(s, m, 0), autoPilot: false,
      commission: { phase: "briefing", prompt: prompt.trim() || prompt, workerIds: [], startedAt: Date.now() },
      camera: { preset: "follow-workflow", seq: s.camera.seq + 1 },
      panelOpen: false,
      commandBar: { ...s.commandBar, open: false, heldPlayback: null },
    });
  },
  advanceCommission: (phase) => set((s) => (canAdvanceCommission(s.commission.phase, phase) ? { commission: { ...s.commission, phase } } : {})),
  summonWorker: (id) => set((s) => {
    if (s.commission.phase !== "mobilizing" || s.commission.workerIds.includes(id)) return {};
    return { commission: { ...s.commission, workerIds: [...s.commission.workerIds, id] } };
  }),
  openCommandBar: (draft, face = "work") => set((s) => {
    // One scenario at a time: the attract loop (running, about to start, or about to move on) holds while
    // the executive composes. `paused` keeps the autopilot timer off; the loop picks up again on close.
    const hold = s.mode === "demo" && s.autoPilot && s.playback !== "paused" && !s.presentation.active;
    const heldPlayback = hold ? s.playback : s.commandBar.open ? s.commandBar.heldPlayback : null;
    return { commandBar: { open: true, draft: draft ?? "", seq: s.commandBar.seq + 1, heldPlayback, face }, ...(hold ? { playback: "paused" as const } : {}) };
  }),
  closeCommandBar: () => set((s) => {
    if (!s.commandBar.open) return {};
    // Resume only what this bar held, and only if nobody took over meanwhile (any transport action clears autoPilot).
    const held = s.commandBar.heldPlayback;
    const resume = held !== null && s.autoPilot && s.playback === "paused";
    return { commandBar: { ...s.commandBar, open: false, heldPlayback: null }, ...(resume && held ? { playback: held } : {}) };
  }),
  grantApproval: (stepId) => set((s) => (s.approvalsGranted.includes(stepId) ? {} : { approvalsGranted: [...s.approvalsGranted, stepId] })),
  setAutoPilot: (autoPilot) => set({ autoPilot }),
  autoAdvance: () => {
    const s = get();
    if (s.mode !== "demo" || !s.autoPilot) return;
    let missionId = s.missionId;
    if (s.playback === "finished") {
      const i = s.missions.findIndex((m) => m.id === s.missionId);
      missionId = s.missions[(i + 1) % s.missions.length]?.id ?? s.missionId;
    } else if (s.playback !== "idle") return;
    const m = missionById(s.missions, missionId);
    // Same transition as startMission, but it keeps `autoPilot` — the user has not taken over.
    set({ missionId, playback: "running", tMs: 0, approvalsGranted: [], snapshot: project(s, m, 0), commission: IDLE_COMMISSION });
  },
  setLive: (live, workers, liveStates) => set((s) => ({ live, workers: workers ?? s.workers, liveStates: liveStates ?? s.liveStates })),
  setLiveSummary: (liveSummary) => set({ liveSummary }),
  toggle: (key) => set((s) => {
    if (key === "bloom") return { bloom: !s.bloom };
    // The older switch is a view of `display`: flipping it is a display change like any other.
    return displayPatch({ ...s.display, workFlow: !s.display.workFlow }, "custom");
  }),
  setDisplayPreset: (preset) => set(displayPatch(DISPLAY_PRESETS[preset], preset)),
  setDisplay: (patch) => set((s) => displayPatch({ ...s.display, ...patch }, "custom")),

  // Round 3 (spec T-8). The day replay hands back the mission it interrupted, at the time it stood, with the
  // executive's commission and approvals as they were.
  ...createRound3Slice(set, get, (s, r) => ({
    missionId: r.missionId,
    tMs: r.tMs,
    playback: r.playback,
    autoPilot: r.autoPilot,
    commission: r.commission,
    approvalsGranted: r.approvalsGranted,
    snapshot: project(s, missionById(s.missions, r.missionId), r.tMs),
    camera: { ...r.camera, seq: s.camera.seq + 1 },
  })),
})));

/** Effective worker state for rendering: live adapter states in Live Mode, snapshot otherwise. */
export function selectWorkerState(s: AppState, workerId: string): WorkerState {
  if (s.mode === "live") return s.liveStates[workerId] ?? "IDLE";
  return s.snapshot.workerStates[workerId] ?? "IDLE";
}

export function selectMission(s: AppState): Mission {
  return missionById(s.missions, s.missionId);
}

export function selectHuman(s: AppState, id: string | null): HumanColleague | null {
  return id ? s.humans.find((h) => h.id === id) ?? s.namedPeople.find((h) => h.id === id) ?? null : null;
}

export function selectWorker(s: AppState, id: string | null): Worker | null {
  return id ? s.workers.find((w) => w.id === id) ?? null : null;
}

/** Workers whose state is anything but IDLE/OFFLINE because of the mission (or the platform, live). Background work never counts. */
export function selectActiveCount(s: AppState): number {
  const ambient = s.mode === "demo" ? new Set(s.snapshot.ambientWorkerIds ?? []) : null;
  return s.workers.filter((w) => {
    if (ambient?.has(w.id)) return false;
    const st = selectWorkerState(s, w.id);
    return st !== "IDLE" && st !== "OFFLINE";
  }).length;
}
