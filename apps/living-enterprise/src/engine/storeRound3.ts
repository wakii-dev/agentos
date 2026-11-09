/**
 * Round 3 slices of the store (spec §Design "Store (Stage R3-0, chỉ thêm)"): the Live work feed, X-Ray,
 * Ask, the 60-second day, What-If and its split view, the coordinator's proposals, and the assumption
 * table (R-32). Spread into `useStore` by engine/store.ts; kept in its own file so store.ts stays in its
 * size budget (G5). Stage R3-1/R3-2 workers call these actions and never edit this file or store.ts;
 * a missing action is asked of the orchestrator.
 *
 * Nothing here talks to the platform: proposals and the assumption table stay in this browser, and
 * Live Mode stays GET-only (R-27, R-32). Read the feed through `selectFeed` (engine/feed.ts), never
 * `liveFeed` directly: only selectFeed applies the assumption table.
 */
import type { StoreApi } from "zustand";
import type { Answer, AssumptionSet, Proposal, WhatIfChange, WorkFeed, XrayLens } from "@/domain/types";
import {
  ASSUMPTIONS_KEY, ASSUMPTIONS_MAX, nextAssumptionSet, parseStoredAssumptions, serializeAssumptions,
  type AssumptionDraft, type StoredAssumptions,
} from "@/domain/assumptions";
import type { AppState, CameraRequest, Commission, PlaybackStatus } from "./store";
import { useWalk } from "./walkStore";

/**
 * What "Một ngày trong 60 giây" puts back when it stops (R-20): the mission, its playback, the camera, and the
 * executive's own part in it (the commission they gave and the approvals they granted), so a mission held at its
 * approval gate is still held there, and still theirs, after the replay.
 */
export interface DayResume {
  missionId: string;
  tMs: number;
  playback: PlaybackStatus;
  autoPilot: boolean;
  camera: CameraRequest;
  commission: Commission;
  approvalsGranted: string[];
}

export interface DayState {
  playing: boolean;
  /** Wall clock (ms epoch) the replay started; null when not playing. */
  startedAt: number | null;
  resume: DayResume | null;
}

/** The table in use and its saved versions (newest last). `corrupt`: the stored value was unreadable and was dropped. */
export interface AssumptionsState extends StoredAssumptions {
  current: AssumptionSet | null;
}

export interface Round3State {
  /** Live Mode's feed as the adapter last built it (T-11). Null until the first read. Demo never uses it. */
  liveFeed: WorkFeed | null;
  xray: { on: boolean; lens: XrayLens };
  ask: { text: string; answer: Answer | null };
  day: DayState;
  whatIf: WhatIfChange | null;
  /** Parallel Universe split view (R-26); only on while a What-If is open. */
  split: boolean;
  proposals: Proposal[];
  assumptions: AssumptionsState;
  /**
   * The two secondary cards that have no state of their own, as the "Thêm" menu leaves them (ui/shell/moreFeatures.ts,
   * owner 2026-11-08: fewer features on the main screen). Off at the start; this session only.
   */
  cards: Record<SecondaryCard, boolean>;
}

export interface Round3Actions {
  setLiveFeed(feed: WorkFeed | null): void;
  /** On/off; the lens is kept unless given ("Xem nơi" opens it on "bottleneck"). */
  setXray(on: boolean, lens?: XrayLens): void;
  setAskText(text: string): void;
  setAnswer(answer: Answer | null): void;
  /** Remembers what to put back, then marks the day as playing. A second start while playing does nothing. */
  startDay(nowMs: number): void;
  /** Stop or close: the mission, playback, autopilot and camera go back to how they were (R-20). */
  stopDay(): void;
  /**
   * The intro or Presentation is taking the stage (store.setIntro("pending"), setPresentation active): the day
   * replay stops first (its mission put back) and walk mode ends at once, with no fly-out, since the show owns the
   * camera from its first frame. One rule for every writer (Header, Settings, the show's own script), so two
   * writers never drive the clock or the camera together.
   */
  leaveForShow(): void;
  openWhatIf(change: WhatIfChange): void;
  /** Changes the open What-If; does nothing when none is open. */
  setWhatIf(patch: Partial<Omit<WhatIfChange, "groupId">>): void;
  /** Closes the What-If and the split view with it. */
  closeWhatIf(): void;
  setSplit(on: boolean): void;
  /** A detected risk shows its proposal; an id already known keeps its status. */
  openProposal(id: string): void;
  /** Records the executive's choice in this session only; nothing is sent (R-27). */
  decideProposal(id: string, status: "accepted" | "declined"): void;
  /** "Lưu bản mới": version + 1, dated today (Vietnam time), kept (10 newest) and used. Null when the draft is not saveable. */
  saveAssumptions(draft: AssumptionDraft, nowMs?: number): AssumptionSet | null;
  /** Use an older saved version for this session. */
  pickAssumptions(version: number): void;
  showCard(card: SecondaryCard, on: boolean): void;
}

/** The coordinator's proposal card (ui/watch) and the heartbeat HUD (ui/pulse). */
export type SecondaryCard = "watch" | "pulse";

export type Round3Slice = Round3State & Round3Actions;

export function loadAssumptions(): AssumptionsState {
  let stored: StoredAssumptions;
  try {
    stored = parseStoredAssumptions(typeof localStorage === "undefined" ? null : localStorage.getItem(ASSUMPTIONS_KEY));
  } catch {
    stored = parseStoredAssumptions(null);
  }
  return { ...stored, current: stored.history[stored.history.length - 1] ?? null };
}

function persistAssumptions(history: readonly AssumptionSet[]): void {
  try {
    if (typeof localStorage !== "undefined") localStorage.setItem(ASSUMPTIONS_KEY, serializeAssumptions(history));
  } catch (err) {
    // Private mode or a full quota: the table still applies for this visit.
    console.warn("assumptions: could not persist the table", err);
  }
}

export const IDLE_DAY: DayState = { playing: false, startedAt: null, resume: null };

type SetState = StoreApi<AppState>["setState"];
type GetState = StoreApi<AppState>["getState"];

/**
 * The slice. `restoreDay` is store.ts's: putting a mission back needs its projection, which lives there.
 */
export function createRound3Slice(set: SetState, get: GetState, restoreDay: (s: AppState, r: DayResume) => Partial<AppState>): Round3Slice {
  return {
    liveFeed: null,
    xray: { on: false, lens: "wip" },
    ask: { text: "", answer: null },
    day: IDLE_DAY,
    whatIf: null,
    split: false,
    proposals: [],
    assumptions: loadAssumptions(),
    cards: { watch: false, pulse: false },

    setLiveFeed: (liveFeed) => set({ liveFeed }),
    setXray: (on, lens) => set((s) => ({ xray: { on, lens: lens ?? s.xray.lens } })),
    setAskText: (text) => set((s) => ({ ask: { ...s.ask, text } })),
    setAnswer: (answer) => set((s) => ({ ask: { ...s.ask, answer } })),
    startDay: (nowMs) => set((s) => {
      if (s.day.playing) return {};
      const resume: DayResume = {
        missionId: s.missionId, tMs: s.tMs, playback: s.playback, autoPilot: s.autoPilot, camera: s.camera,
        commission: s.commission, approvalsGranted: s.approvalsGranted,
      };
      return { day: { playing: true, startedAt: nowMs, resume } };
    }),
    stopDay: () => {
      const s = get();
      const r = s.day.resume;
      set({ ...(r ? restoreDay(s, r) : {}), day: IDLE_DAY });
    },
    leaveForShow: () => {
      if (get().day.playing) get().stopDay();
      const walk = useWalk.getState();
      if (walk.phase !== "idle") walk.finishExit();
    },
    openWhatIf: (whatIf) => set({ whatIf }),
    setWhatIf: (patch) => set((s) => (s.whatIf ? { whatIf: { ...s.whatIf, ...patch } } : {})),
    closeWhatIf: () => set({ whatIf: null, split: false }),
    setSplit: (on) => set((s) => (on && !s.whatIf ? {} : { split: on })),
    openProposal: (id) => set((s) => (s.proposals.some((p) => p.id === id) ? {} : { proposals: [...s.proposals, { id, status: "open" }] })),
    decideProposal: (id, status) => set((s) => ({ proposals: s.proposals.map((p) => (p.id === id ? { ...p, status } : p)) })),
    saveAssumptions: (draft, nowMs = Date.now()) => {
      const { history } = get().assumptions;
      const next = nextAssumptionSet(history, draft, nowMs);
      if (!next) return null;
      const kept = [...history, next].slice(-ASSUMPTIONS_MAX);
      persistAssumptions(kept);
      set({ assumptions: { history: kept, current: next, corrupt: false } });
      return next;
    },
    pickAssumptions: (version) => set((s) => {
      const picked = s.assumptions.history.find((a) => a.version === version);
      return picked ? { assumptions: { ...s.assumptions, current: picked } } : {};
    }),
    showCard: (card, on) => set((s) => (s.cards[card] === on ? {} : { cards: { ...s.cards, [card]: on } })),
  };
}
