/**
 * Sự kiện sống của MỘT phiên dạy — `GET /teach/{id}/events` (spec
 * `teach-recorded-workflow-e2e` R-1 · D-13; hợp đồng BE:
 * `docs/_handoff/teach-recorded-workflow-e2e-stage-1-S1F.md`).
 *
 * Vì sao có file này: Portal và Cowork mở CÙNG một phiên; mọi ghi vẫn đi qua route REST
 * hiện có, route ghi xong thì server nối một dòng `teach_session_events` (seq đơn điệu,
 * không lỗ) và đánh thức stream. File này chỉ ĐỌC stream đó và chuẩn hoá frame thành
 * `TeachSessionEvent`; chuyển sự kiện thành hành động của `teachReducer` là việc của
 * `components/teach/teachLiveReducer.ts` (INV-1: reducer là writer duy nhất).
 *
 * Frame server: `id: <seq>` · `event: <kind>` · `data: {seq, kind, at, door, payload}`,
 * cộng `: ping` mỗi 25 s (parser bỏ qua). `seq` nằm cả trong `data` nên client không cần
 * đọc dòng `id:`.
 *
 * Nối lại: `Last-Event-ID = <seq lớn nhất đã thấy>` — do `lib/sse.ts::subscribeSse` lo (cửa
 * DUY NHẤT đọc `text/event-stream`, rules §3.7; lùi thời gian có jitter, dừng hẳn khi 4xx).
 * File này không có vòng nối lại riêng.
 */
import { subscribeSse, type SseEvent } from "@/lib/sse";

/** Các loại sự kiện phiên dạy server phát (`services/runtime/teach_events.KINDS`). */
export type TeachEventKind =
  | "chat_turn"
  | "draft_patch"
  | "recording.saved"
  | "test_replay.started"
  | "test_replay.done";

const KINDS: ReadonlySet<string> = new Set<TeachEventKind>([
  "chat_turn", "draft_patch", "recording.saved", "test_replay.started", "test_replay.done",
]);

export interface TeachSessionEvent {
  seq: number;
  kind: TeachEventKind;
  at: string | null;
  /** `portal` | `cowork` | `server` | null — cửa sinh ra sự kiện. */
  door: string | null;
  payload: Record<string, unknown>;
}

/** Chuẩn hoá một frame SSE; frame lạ (kind ngoài hợp đồng, thiếu seq) ⇒ `null`. */
export function parseTeachEvent(frame: SseEvent): TeachSessionEvent | null {
  const data = frame.data && typeof frame.data === "object" ? (frame.data as Record<string, unknown>) : null;
  if (!data) return null;
  const kind = String(data.kind ?? frame.event);
  const seq = Number(data.seq);
  if (!KINDS.has(kind) || !Number.isInteger(seq) || seq < 0) return null;
  const payload = data.payload && typeof data.payload === "object" && !Array.isArray(data.payload)
    ? (data.payload as Record<string, unknown>)
    : {};
  return {
    seq,
    kind: kind as TeachEventKind,
    at: typeof data.at === "string" ? data.at : null,
    door: typeof data.door === "string" ? data.door : null,
    payload,
  };
}

export interface TeachEventsSubscription {
  /** Seq bắt đầu (sự kiện có seq LỚN HƠN số này mới được phát lại). */
  fromSeq: number;
  onEvent: (event: TeachSessionEvent) => void;
  /** Phiên không còn đọc được (404 khác chủ / 401 / 403) — stream dừng hẳn. */
  onClosed?: (reason: string) => void;
}

/** Mở stream sự kiện của phiên (tự nối lại từ seq lớn nhất đã thấy). Trả về hàm dừng. */
export function subscribeTeachEvents(sessionId: string, sub: TeachEventsSubscription): () => void {
  const controller = new AbortController();
  void subscribeSse(`/teach/${encodeURIComponent(sessionId)}/events`, {
    signal: controller.signal,
    lastEventId: String(Math.max(0, Math.trunc(sub.fromSeq))),
    onEvent: (frame) => {
      const event = parseTeachEvent(frame);
      if (event) sub.onEvent(event);
    },
    onFatal: (error) => sub.onClosed?.(`http_${error.status}`),
  });
  return () => controller.abort();
}
