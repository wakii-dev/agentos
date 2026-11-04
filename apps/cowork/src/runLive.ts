/**
 * A shift watched live from Cowork (spec teach-recorded-workflow-e2e R-16, D-13):
 * the same `GET /runs/{run_id}/events` stream the Portal reads, folded into one
 * state — phase, each map step's items i/N with their row labels, the rows
 * waiting for a sign-in, and whether the end-of-shift summary is ready.
 *
 * The run stream carries the ADR-0005 envelope `{event, data, ts}`; the three
 * kinds this spec added (`map_item`, `awaiting_login`, `run_result`) have closed
 * contract shapes, the rest (`run.<status>`, `step.<status>`,
 * `run.login_resolved`) are the store's audit events.
 *
 * The first connection reads the run's stream FROM THE START (`RUN_STREAM_FROM_START`):
 * a run already waiting for a sign-in when Cowork opens it still shows its box
 * (review UI-2). Every fold below sets state, so a replayed event is harmless.
 *
 * A sign-in box closes on the SERVER's word (the row moved on, the run was
 * resumed, or it ended) — so pressing "Tôi đã đăng nhập" in the Portal closes it
 * here too, and vice versa (R-16 lane).
 */
import type { components } from "../../../contracts/generated/ts/openapi";

import { RUN_PHASES, isChatCard, type ErrorRecoveryCard, type RunPhase, type RunResultCard } from "./cards";
import { isTerminal } from "./runStatus";
import { jsonObject, type SseEvent } from "./sseEvents";

type Schemas = components["schemas"];
export type MapItemEvent = Schemas["RunMapItemEvent"];
export type AwaitingLoginEvent = Schemas["RunAwaitingLoginEvent"];
export type RunResultEvent = Schemas["RunResultEvent"];
export type MapItemStatus = MapItemEvent["status"];

export type MapItemView = { readonly status: MapItemStatus; readonly rowLabel: string | null };

export type MapView = {
  readonly total: number;
  readonly items: Readonly<Record<number, MapItemView>>;
  /** Envelope `ts` (epoch ms) of the first / latest `map_item` of this map — the
   * remaining-time estimate's clock (the server's, so a replayed stream does not
   * look instant). Absent when the frames carried no readable `ts`. */
  readonly firstAt?: number;
  readonly lastAt?: number;
};

export type LoginWait = AwaitingLoginEvent & {
  /** `true` once THIS door pressed "Tôi đã đăng nhập" and the server accepted it. */
  readonly resumeSent: boolean;
};

export type RunLiveState = {
  readonly runId: string;
  readonly phase: RunPhase | null;
  readonly maps: Readonly<Record<string, MapView>>;
  readonly logins: readonly LoginWait[];
  readonly result: RunResultEvent | null;
};

/** `Last-Event-ID` of the first connection: the server replays every event id > 0. */
export const RUN_STREAM_FROM_START = "0";

export function emptyRun(runId: string): RunLiveState {
  return { runId, phase: null, maps: {}, logins: [], result: null };
}

export type RunLiveEvent =
  | { readonly kind: "map_item"; readonly data: MapItemEvent; readonly ts?: number }
  | { readonly kind: "awaiting_login"; readonly data: AwaitingLoginEvent }
  | { readonly kind: "run_result"; readonly data: RunResultEvent }
  | { readonly kind: "phase"; readonly phase: RunPhase }
  | { readonly kind: "login_resolved"; readonly stepId: string | null }
  | { readonly kind: "step"; readonly stepId: string };

const MAP_STATUSES = new Set(["pending", "running", "ok", "failed", "awaiting_login", "account_mismatch"]);

/** One SSE event of the run stream → what it means here, or `null` (not ours / malformed). */
export function readRunEvent(sse: SseEvent): RunLiveEvent | null {
  const envelope = jsonObject(sse.data);
  const name = typeof envelope?.event === "string" ? envelope.event : sse.event;
  const data = envelope && typeof envelope.data === "object" && envelope.data !== null
    ? (envelope.data as Record<string, unknown>)
    : null;
  if (!data) return null;
  if (name === "map_item") {
    const ok = typeof data.step_id === "string" && Number.isInteger(data.index) &&
      Number.isInteger(data.total) && MAP_STATUSES.has(String(data.status));
    if (!ok) return null;
    const ts = typeof envelope?.ts === "string" ? Date.parse(envelope.ts) : Number.NaN;
    return Number.isFinite(ts)
      ? { kind: "map_item", data: data as unknown as MapItemEvent, ts }
      : { kind: "map_item", data: data as unknown as MapItemEvent };
  }
  if (name === "awaiting_login") {
    const ok = typeof data.step_id === "string" && typeof data.origin === "string" &&
      (data.profile_mode === "default" || data.profile_mode === "isolated");
    return ok ? { kind: "awaiting_login", data: data as unknown as AwaitingLoginEvent } : null;
  }
  if (name === "run_result") {
    const ok = typeof data.run_id === "string" &&
      ["verified", "held", "none"].includes(String(data.narrative_status));
    return ok ? { kind: "run_result", data: data as unknown as RunResultEvent } : null;
  }
  if (name === "run.login_resolved") {
    return { kind: "login_resolved", stepId: typeof data.step_id === "string" ? data.step_id : null };
  }
  if (name.startsWith("run.")) {
    const phase = name.slice(4);
    return (RUN_PHASES as readonly string[]).includes(phase) ? { kind: "phase", phase: phase as RunPhase } : null;
  }
  if (name.startsWith("step.") && typeof data.step_id === "string") return { kind: "step", stepId: data.step_id };
  return null;
}

function sameWait(a: AwaitingLoginEvent, b: AwaitingLoginEvent): boolean {
  return a.step_id === b.step_id && (a.row_label ?? null) === (b.row_label ?? null);
}

export function applyRunEvent(state: RunLiveState, event: RunLiveEvent): RunLiveState {
  switch (event.kind) {
    case "map_item": {
      const d = event.data;
      const map = state.maps[d.step_id] ?? { total: d.total, items: {} };
      const item: MapItemView = { status: d.status, rowLabel: d.row_label ?? map.items[d.index]?.rowLabel ?? null };
      const clock = event.ts === undefined ? {} : {
        firstAt: Math.min(map.firstAt ?? event.ts, event.ts),
        lastAt: Math.max(map.lastAt ?? event.ts, event.ts),
      };
      const next: MapView = { ...map, ...clock, total: d.total, items: { ...map.items, [d.index]: item } };
      const maps = { ...state.maps, [d.step_id]: next };
      // The row moved past its sign-in: its box closes (whichever door resumed it).
      const logins = d.status === "awaiting_login"
        ? state.logins
        : state.logins.filter((w) => !(w.step_id === d.step_id && (w.row_label ?? null) === item.rowLabel));
      return { ...state, maps, logins };
    }
    case "awaiting_login": {
      const kept = state.logins.filter((w) => !sameWait(w, event.data));
      return { ...state, phase: "awaiting_login", logins: [...kept, { ...event.data, resumeSent: false }] };
    }
    case "run_result":
      return { ...state, result: event.data };
    case "login_resolved":
      // The step the server names closes; no step named ⇒ every box (older payload).
      return { ...state, logins: event.stepId === null ? [] : state.logins.filter((w) => w.step_id !== event.stepId) };
    case "step":
      // A plain (non-map) machine step that moved on no longer waits.
      return { ...state, logins: state.logins.filter((w) => w.row_label != null || w.step_id !== event.stepId) };
    case "phase":
      return {
        ...state,
        phase: event.phase,
        logins: event.phase === "running" || isTerminal(event.phase) ? [] : state.logins,
      };
  }
}

/** This door's resume was accepted: say so on the box until the server closes it. */
export function markResumeSent(state: RunLiveState, wait: AwaitingLoginEvent): RunLiveState {
  return { ...state, logins: state.logins.map((w) => (sameWait(w, wait) ? { ...w, resumeSent: true } : w)) };
}

/** Item states after which a row will not move again in this run. */
const FINISHED_ITEM: ReadonlySet<MapItemStatus> = new Set(["ok", "failed", "account_mismatch"]);

export type MapProgress = {
  readonly total: number;
  /** Rows finished (ok + failed + account mismatch). */
  readonly done: number;
  readonly ok: number;
  readonly failed: number;
  /** 1-based row being worked on (`running`, else the next not-finished one), or `null` when all done. */
  readonly current: number | null;
  /** Rough seconds left, from the server clock of this map's frames; `null` = not enough to say. */
  readonly remainingSeconds: number | null;
};

/**
 * "Đang xử lý dòng x/N · còn khoảng …" for one map (spec 10 trạng thái UI,
 * Executing). The estimate is the average time per finished row so far × rows
 * left — said only once at least two rows finished and the clock moved, so a
 * single fast row never promises "còn 0 phút".
 */
export function mapProgress(map: MapView): MapProgress {
  const items = Object.entries(map.items).map(([i, item]) => [Number(i), item] as const);
  const done = items.filter(([, item]) => FINISHED_ITEM.has(item.status)).length;
  const ok = items.filter(([, item]) => item.status === "ok").length;
  const failed = done - ok;
  const running = items.filter(([, item]) => item.status === "running").map(([i]) => i);
  let current: number | null = running.length > 0 ? Math.min(...running) + 1 : null;
  if (current === null && done < map.total) {
    const next = Array.from({ length: map.total }, (_, i) => i).find((i) => {
      const item = map.items[i];
      return !item || !FINISHED_ITEM.has(item.status);
    });
    current = next === undefined ? null : next + 1;
  }
  const elapsed = map.firstAt !== undefined && map.lastAt !== undefined ? map.lastAt - map.firstAt : 0;
  const remainingSeconds = done >= 2 && elapsed > 0 && done < map.total
    ? Math.round(((elapsed / done) * (map.total - done)) / 1000)
    : null;
  return { total: map.total, done, ok, failed, current, remainingSeconds };
}

/** `còn khoảng 28 phút` / `còn chưa tới 1 phút` — plain words, no seconds counter. */
export function remainingLabel(seconds: number): string {
  if (seconds < 60) return "còn chưa tới 1 phút";
  const minutes = Math.ceil(seconds / 60);
  if (minutes < 60) return `còn khoảng ${minutes} phút`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest === 0 ? `còn khoảng ${hours} giờ` : `còn khoảng ${hours} giờ ${rest} phút`;
}

/** `[0] HN ✅` — the label shown for one map item. */
export function itemLabel(index: number, item: MapItemView | undefined): string {
  return item?.rowLabel ? item.rowLabel : `Lượt ${index + 1}`;
}

export function mapItemStatusLabel(status: MapItemStatus): string {
  switch (status) {
    case "pending":
      return "Chưa chạy";
    case "running":
      return "Đang chạy";
    case "ok":
      return "Xong";
    case "failed":
      return "Lỗi";
    case "awaiting_login":
      return "Chờ đăng nhập";
    case "account_mismatch":
      return "Sai tài khoản — đã dừng, không tải";
  }
}

/**
 * `GET /runs/{id}/summary` → the `run_result` card it stands for, or `null`.
 *
 * A row-by-row run (cowork-sheet-row-enrich) that ended after the chat relay
 * gave up still shows its `diff` / `summary` here — the same card the chat
 * stream would have drawn. Both go through the card guard (`isChatCard`): a
 * malformed extra drops the whole card rather than drawing a wrong number.
 */
export function summaryCard(summary: unknown): RunResultCard | null {
  const s = summary as Schemas["RunSummary"] | null;
  if (!s || typeof s.run_id !== "string" || !s.numbers || typeof s.numbers.counts !== "object") return null;
  const verified = s.narrative_status === "verified";
  const card: unknown = {
    card: "run_result",
    run_id: s.run_id,
    numbers: { counts: s.numbers.counts, ...(s.numbers.rules ? { rules: s.numbers.rules } : {}) },
    narrative: verified ? (s.narrative ?? null) : null,
    narrative_status: s.narrative_status,
    artifacts: s.artifacts ?? [],
    ...(s.diff !== undefined ? { diff: s.diff } : {}),
    ...(s.summary !== undefined ? { summary: s.summary } : {}),
    // Copied WHOLE (spec chat-run-result-tables F-10): the view cuts to 20 rows; no second cap here.
    ...(s.results !== undefined ? { results: s.results } : {}),
  };
  return isChatCard(card) && card.card === "run_result" ? card : null;
}

/**
 * `GET /runs/{id}/summary` → its `recovery` (the `error_recovery` card), or `null`.
 *
 * A page-read run that ended `partially_failed` after the chat relay gave up
 * still offers "Thử lại các dòng lỗi" — the same card the chat stream would have
 * drawn (built by the same server builder). Through the card guard: anything
 * the contract does not admit draws nothing.
 */
export function summaryRecovery(summary: unknown): ErrorRecoveryCard | null {
  const recovery = (summary as Schemas["RunSummary"] | null)?.recovery;
  if (recovery === undefined || recovery === null) return null;
  return isChatCard(recovery) && recovery.card === "error_recovery" ? recovery : null;
}
