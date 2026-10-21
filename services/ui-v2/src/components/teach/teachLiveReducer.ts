/**
 * Sự kiện sống của phiên dạy → state (spec `teach-recorded-workflow-e2e` R-1 · D-13).
 *
 * KHÔNG phải state container thứ hai: `teachReducer` (writer DUY NHẤT, rules §3.4 INV-1)
 * ủy các hành động `LIVE_*` cho hàm thuần dưới đây — tách file chỉ vì ngân sách dòng
 * (§6.2), cùng mẫu với `teachDeviceReducer`. Mỗi sự kiện server là MỘT hành động:
 *
 *   • `chat_turn`        → thêm lượt chat của cửa kia (khử trùng theo `turn_id` + `role`).
 *   • `draft_patch`      → bản nháp server mới hơn bản đang giữ ⇒ xin nạp lại (`reloadNonce`).
 *   • `recording.saved`  → bản ghi của một bước đổi ⇒ nạp lại bản nháp + danh sách bản ghi,
 *                           và lần chạy thử quy trình trước đó hết hiệu lực (R-10).
 *   • `test_replay.*`    → con trỏ "lần chạy thử mới nhất" của bước (`state.device.tests`).
 *
 * Thứ tự: `seq` đơn điệu, không lỗ (AD-S1F-1). Sự kiện có `seq` ≤ seq đã áp là bản phát
 * lại (mở trang / nối lại) — bản nháp `HYDRATE` đã phản ánh nó nên chỉ dùng để dựng lại
 * con trỏ chạy thử, không đụng chat/bản nháp. Ghi bị 409 `draft_version_stale` ⇒
 * `LIVE_DRAFT_STALE` ⇒ nạp lại (cửa kia đã ghi trước).
 */
import type { TeachSessionEvent } from "@/lib/teachEventsApi";
import type { TeachMessage } from "@/lib/teachApi";
import type { TeachState, TeachTurn } from "@/components/teach/teachReducer";
import { reduceDevice } from "@/components/teach/teachDeviceReducer";

export interface TeachSyncState {
  /** Seq lớn nhất đã áp (bản nháp hoặc sự kiện). */
  lastSeq: number;
  /** Tăng ⇒ hook nạp lại `GET /teach/{id}` (rồi `HYDRATE`). */
  reloadNonce: number;
  /** Tăng ⇒ hook nạp lại danh sách bản ghi của phiên. */
  recordingsNonce: number;
}

export const initialTeachSyncState: TeachSyncState = { lastSeq: 0, reloadNonce: 0, recordingsNonce: 0 };

export type TeachLiveAction =
  | { type: "LIVE_EVENT"; event: TeachSessionEvent }
  /** Một lần ghi bị từ chối vì bản nháp đã đổi ở cửa kia ⇒ nạp lại. */
  | { type: "LIVE_DRAFT_STALE" };

export function isLiveAction(action: { type: string }): action is TeachLiveAction {
  return action.type === "LIVE_EVENT" || action.type === "LIVE_DRAFT_STALE";
}

/** `HYDRATE` dời điểm đã áp lên `last_event_seq` của bản nháp (không bao giờ lùi). */
export function hydratedSync(sync: TeachSyncState, lastEventSeq: number | undefined): TeachSyncState {
  const seq = typeof lastEventSeq === "number" && lastEventSeq > sync.lastSeq ? lastEventSeq : sync.lastSeq;
  return seq === sync.lastSeq ? sync : { ...sync, lastSeq: seq };
}

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

/** Thêm một lượt chat của cửa kia; lượt đã có (cùng `turn_id` + `role`) thì không nhân đôi. */
export function mergeChatTurn(state: TeachState, payload: Record<string, unknown>): TeachTurn[] {
  const role = payload.role === "user" ? "user" : payload.role === "assistant" ? "assistant" : null;
  const turnId = text(payload.turn_id);
  if (!role || !turnId) return state.turns;
  const card = payload.card && typeof payload.card === "object" ? (payload.card as Record<string, unknown>) : null;
  const index = state.turns.findIndex((turn) => turn.turn_id === turnId && turn.role === role);
  if (index >= 0) {
    if (!card || state.turns[index].card) return state.turns;
    return state.turns.map((turn, i) => (i === index ? { ...turn, card } : turn));
  }
  if (state.sending) {
    // Lượt của CHÍNH cửa này đang chạy: câu người dùng đã hiện (chưa có mã) ⇒ gắn mã vào
    // nó; câu trả lời đang stream ⇒ `TURN_DONE` sẽ chốt — không thêm bản thứ hai.
    if (role === "assistant") return state.turns;
    const own = state.turns.map((turn) => turn.role === "user" && !turn.turn_id).lastIndexOf(true);
    if (own >= 0) return state.turns.map((turn, i) => (i === own ? { ...turn, turn_id: turnId } : turn));
  }
  const message: TeachMessage = {
    role, content: text(payload.content), phase: text(payload.phase) || null, turn_id: turnId, card,
  };
  return [...state.turns, { ...message, streaming: false }];
}

/** Thuần: cùng (state, action) ⇒ cùng kết quả. */
export function reduceLive(state: TeachState, action: TeachLiveAction): TeachState {
  const sync = state.sync;
  if (action.type === "LIVE_DRAFT_STALE") {
    return { ...state, sync: { ...sync, reloadNonce: sync.reloadNonce + 1 } };
  }
  const { event } = action;
  const live = event.seq > sync.lastSeq;
  const payload = event.payload;

  if (event.kind === "test_replay.started" || event.kind === "test_replay.done") {
    const stepKey = text(payload.step_key);
    const testReplayId = text(payload.test_replay_id);
    if (!stepKey || !testReplayId) return live ? { ...state, sync: { ...sync, lastSeq: event.seq } } : state;
    const { device, draftChanged } = reduceDevice(state.device, {
      type: "DEVICE_TEST_SEEN", stepKey, testReplayId, verdict: text(payload.verdict) || "pending", seq: event.seq, live,
    });
    return {
      ...state,
      device,
      trialStale: draftChanged ? state.trial !== null : state.trialStale,
      sync: live ? { ...sync, lastSeq: event.seq } : sync,
    };
  }
  if (!live) return state;
  const advanced = { ...sync, lastSeq: event.seq };

  switch (event.kind) {
    case "chat_turn":
      return { ...state, turns: mergeChatTurn(state, payload), sync: advanced };
    case "draft_patch": {
      const version = Number(payload.draft_version);
      const known = state.draft?.draft_version;
      const newer = !Number.isFinite(version) || typeof known !== "number" || version > known;
      return { ...state, sync: newer ? { ...advanced, reloadNonce: sync.reloadNonce + 1 } : advanced };
    }
    case "recording.saved":
      return {
        ...state,
        trialStale: state.trial !== null,
        sync: { ...advanced, reloadNonce: sync.reloadNonce + 1, recordingsNonce: sync.recordingsNonce + 1 },
      };
    default:
      return { ...state, sync: advanced };
  }
}
