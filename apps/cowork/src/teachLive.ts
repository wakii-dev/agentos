/**
 * One teach session, two doors (spec teach-recorded-workflow-e2e R-1, D-13) —
 * the Cowork side's single writer of the session it shows.
 *
 * Hydrate from `GET /teach/{id}`, then fold `GET /teach/{id}/events` in order:
 * a turn typed in the Portal arrives as `chat_turn` and is drawn here; a turn
 * typed here is drawn at once (pending) and replaced by its own `chat_turn`
 * when the server has stored it, so it is never shown twice. Lines are keyed
 * `turn_id:role` — the de-dup rule the contract names. A `draft_patch` or a
 * `recording.saved` only says WHAT changed; the panel reloads (no diff shipped).
 *
 * Pure: the hook dispatches, this decides — and the tests pin the decisions.
 */
import type { components } from "../../../contracts/generated/ts/openapi";

import { type RunResultCard, isChatCard } from "./cards";
import { jsonObject, type SseEvent } from "./sseEvents";
import { type TeachDraftView, teachDraftView } from "./teachDraftModel";

type Schemas = components["schemas"];
export type TeachSessionSummary = Schemas["TeachSessionSummary"];
export type TeachSessionDetail = Schemas["TeachSessionDetail"];
export type TeachSessionEvent = Schemas["TeachSessionEvent"];
export type TestReplayVerdict = Schemas["DeviceTestReplayVerdict"];

/** `[A-Za-z0-9_-]{1,128}` — the id rule the host applies to a link, re-checked here. */
const SESSION_ID = /^[A-Za-z0-9_-]{1,128}$/;

export type TeachLine = {
  readonly key: string;
  readonly who: "me" | "tim";
  readonly text: string;
  /** A `run_result` (or other) card a stored turn carries. */
  readonly card: RunResultCard | null;
  /** Bóng câu hỏi còn chờ (tô màu cảnh báo); mặc định là bóng thường. */
  readonly kind?: "question";
};

export type TeachLiveState = {
  readonly sessionId: string | null;
  readonly name: string;
  readonly phase: string;
  readonly draftVersion: number;
  /** Highest seq applied — the `Last-Event-ID` to resume from. */
  readonly lastSeq: number;
  /** Stored turns, in order, keyed `turn_id:role`. */
  readonly lines: readonly TeachLine[];
  /** Turns typed HERE that the server has not echoed yet (FIFO). */
  readonly pendingMine: readonly string[];
  /** Tím's answer streaming back to THIS door's turn, until its stored turn arrives. */
  readonly streaming: { readonly text: string; readonly open: boolean; readonly stored: boolean } | null;
  /** Bumped by `draft_patch` / `recording.saved`: the panel refetches what it shows. */
  readonly reloadTick: number;
  /** The draft projection (hiểu việc · các bước · file mẫu), re-read on each hydrate (R-3). */
  readonly draft: TeachDraftView;
  /** Latest verdict per machine step (`test_replay.*`). */
  readonly testReplays: Readonly<Record<string, { readonly id: string; readonly verdict: TestReplayVerdict }>>;
};

export const EMPTY_TEACH: TeachLiveState = {
  sessionId: null,
  name: "",
  phase: "",
  draftVersion: 0,
  lastSeq: 0,
  lines: [],
  pendingMine: [],
  streaming: null,
  reloadTick: 0,
  draft: teachDraftView(null),
  testReplays: {},
};

export type TeachLiveAction =
  | { readonly type: "hydrate"; readonly detail: TeachSessionDetail }
  | { readonly type: "event"; readonly event: TeachSessionEvent }
  | { readonly type: "sent"; readonly text: string }
  | { readonly type: "delta"; readonly text: string }
  | { readonly type: "stream_end" }
  | { readonly type: "send_failed" }
  | { readonly type: "close" };

/** `{ok, data}` → the detail, or `null` when the envelope is not one. */
export function readTeachDetail(payload: unknown): TeachSessionDetail | null {
  const data = (payload as { data?: unknown } | null)?.data;
  if (!data || typeof data !== "object") return null;
  const detail = data as Record<string, unknown>;
  if (typeof detail.session_id !== "string" || !SESSION_ID.test(detail.session_id)) return null;
  if (typeof detail.draft_version !== "number" || typeof detail.last_event_seq !== "number") return null;
  return detail as TeachSessionDetail;
}

/** `TeachSessionPage` → its rows (a row without a usable id is dropped). */
export function readTeachSessionPage(payload: unknown): TeachSessionSummary[] {
  const rows = (payload as { data?: unknown } | null)?.data;
  if (!Array.isArray(rows)) return [];
  return rows.filter(
    (row): row is TeachSessionSummary =>
      typeof row === "object" && row !== null &&
      typeof (row as { session_id?: unknown }).session_id === "string" &&
      SESSION_ID.test((row as { session_id: string }).session_id),
  );
}

/** A `rai-cowork://teach?id=…` payload from the host: an id, a refusal, or noise. */
export function readTeachOpen(payload: unknown): { sessionId: string } | { refused: string } | null {
  if (!payload || typeof payload !== "object") return null;
  const value = payload as Record<string, unknown>;
  if (typeof value.error === "string") return { refused: value.error };
  const id = value.session_id;
  return typeof id === "string" && SESSION_ID.test(id) ? { sessionId: id } : null;
}

const KINDS = new Set(["chat_turn", "draft_patch", "recording.saved", "test_replay.started", "test_replay.done"]);

/** One SSE event of `/teach/{id}/events` → a validated TeachSessionEvent, or `null`. */
export function readTeachEvent(sse: SseEvent): TeachSessionEvent | null {
  const body = jsonObject(sse.data);
  if (!body || typeof body.seq !== "number" || typeof body.kind !== "string") return null;
  if (!KINDS.has(body.kind) || !body.payload || typeof body.payload !== "object") return null;
  return body as unknown as TeachSessionEvent;
}

function cardOfTurn(card: unknown): RunResultCard | null {
  return isChatCard(card) && card.card === "run_result" ? card : null;
}

function lineOf(turn: { turn_id?: unknown; role?: unknown; content?: unknown; card?: unknown }): TeachLine | null {
  if (turn.role !== "user" && turn.role !== "assistant") return null;
  const text = typeof turn.content === "string" ? turn.content : "";
  const card = cardOfTurn(turn.card);
  if (!text && !card) return null;
  const id = typeof turn.turn_id === "string" ? turn.turn_id : "";
  return { key: `${id}:${turn.role}`, who: turn.role === "user" ? "me" : "tim", text, card };
}

function upsert(lines: readonly TeachLine[], line: TeachLine): TeachLine[] {
  const at = lines.findIndex((l) => l.key === line.key);
  if (at === -1) return [...lines, line];
  return lines.map((l, i) => (i === at ? line : l));
}

function applyEvent(state: TeachLiveState, event: TeachSessionEvent): TeachLiveState {
  // Replay from Last-Event-ID may repeat an event, never skip one.
  if (event.seq <= state.lastSeq) return state;
  const next = { ...state, lastSeq: event.seq };
  const payload = event.payload as Record<string, unknown>;
  switch (event.kind) {
    case "chat_turn": {
      const line = lineOf(payload);
      if (!line) return next;
      const lines = upsert(state.lines, line);
      if (line.who === "me") {
        // Our own turn came back stored: drop its pending echo (door, else text).
        const head = state.pendingMine[0];
        const mine = event.door === "cowork" || (head !== undefined && head.trim() === line.text.trim());
        return { ...next, lines, pendingMine: mine ? state.pendingMine.slice(1) : state.pendingMine };
      }
      const streaming = state.streaming?.open ? { ...state.streaming, stored: true } : null;
      return { ...next, lines, streaming };
    }
    case "draft_patch": {
      const version = typeof payload.draft_version === "number" ? payload.draft_version : state.draftVersion;
      return { ...next, draftVersion: Math.max(version, state.draftVersion), reloadTick: state.reloadTick + 1 };
    }
    case "recording.saved":
      return { ...next, reloadTick: state.reloadTick + 1 };
    case "test_replay.started":
    case "test_replay.done": {
      const stepKey = payload.step_key;
      const id = payload.test_replay_id;
      const verdict = payload.verdict as TestReplayVerdict;
      if (typeof stepKey !== "string" || typeof id !== "string") return next;
      return { ...next, testReplays: { ...state.testReplays, [stepKey]: { id, verdict } } };
    }
  }
  return next;
}

export function teachLiveReducer(state: TeachLiveState, action: TeachLiveAction): TeachLiveState {
  switch (action.type) {
    case "hydrate": {
      const d = action.detail;
      const history = Array.isArray(d.chat_history) ? d.chat_history : [];
      const lines = history.map((turn) => lineOf(turn)).filter((l): l is TeachLine => l !== null);
      const same = state.sessionId === d.session_id;
      return {
        ...(same ? state : EMPTY_TEACH),
        sessionId: d.session_id,
        name: typeof d.name === "string" ? d.name : "",
        phase: d.phase,
        draftVersion: d.draft_version,
        // A reload never moves the resume point backwards.
        lastSeq: same ? Math.max(state.lastSeq, d.last_event_seq) : d.last_event_seq,
        lines: same ? lines.reduce(upsert, [...state.lines]) : lines,
        // `d` is already the unwrapped `data`; teachDraftView reads it as the root.
        draft: teachDraftView(d),
      };
    }
    case "event":
      return state.sessionId ? applyEvent(state, action.event) : state;
    case "sent":
      return { ...state, pendingMine: [...state.pendingMine, action.text], streaming: { text: "", open: true, stored: false } };
    case "delta": {
      const current = state.streaming ?? { text: "", open: true, stored: false };
      return { ...state, streaming: { ...current, text: current.text + action.text } };
    }
    case "stream_end":
      // Stored already ⇒ the stored turn is on screen; otherwise keep the text
      // until its `chat_turn` arrives (no gap between the two).
      if (!state.streaming || state.streaming.stored) return { ...state, streaming: null };
      return { ...state, streaming: { ...state.streaming, open: false } };
    case "send_failed":
      // The turn never reached the server: it must not stay on screen as if sent.
      return { ...state, pendingMine: state.pendingMine.slice(0, -1), streaming: null };
    case "close":
      return EMPTY_TEACH;
  }
}

/** What the conversation shows: stored turns, the analysis notes and the questions
 * still waiting for the person (DERIVED bubbles — not stored turns), then this door's
 * not-yet-stored ones. */
export function visibleLines(state: TeachLiveState): TeachLine[] {
  // A (cowork-teach-ux-3): the hỏi–đáp lives in the chat, not a side panel. Each
  // blocking rule-question shows as a highlighted (warn) assistant bubble IN the
  // flow, so the person reads it and answers right here; an analysis clarification
  // is a note (teach-unpivot-honest-build R-2) — a plain Tím bubble, since no step
  // waits on it. Both are DERIVED from the draft (not a chat_turn): keyed by their
  // text so a reload does not duplicate them, and gone when the draft no longer
  // carries them. Never written to `lines`/`chat_history`, never sent to the server.
  // Questions come last, closest to the composer. The old "Em hiểu việc…" summary
  // bubble is gone (it lived in two places and drifted downward on every new turn — #1).
  const notes: TeachLine[] = state.draft.understanding.notes.map((n) => ({
    key: `note:${n}`,
    who: "tim" as const,
    text: n,
    card: null,
  }));
  const questions: TeachLine[] = state.draft.understanding.openQuestions.map((q) => ({
    key: `question:${q}`,
    who: "tim" as const,
    text: q,
    card: null,
    kind: "question" as const,
  }));
  const pending = state.pendingMine.map((text, i) => ({ key: `pending:${i}`, who: "me" as const, text, card: null }));
  const tim = state.streaming?.text ? [{ key: "pending:tim", who: "tim" as const, text: state.streaming.text, card: null }] : [];
  return [...state.lines, ...notes, ...questions, ...pending, ...tim];
}
