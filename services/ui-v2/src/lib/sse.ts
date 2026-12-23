/**
 * SSE-over-fetch cho UI-V2 — `http.ts::call` đọc cả body rồi parse JSON nên không
 * dùng được cho stream. Module này là cửa DUY NHẤT để đọc `text/event-stream`
 * (rules.md §3.7: cấm raw fetch trong page/component — gọi qua lib).
 *
 * Vì sao POST + fetch chứ không `EventSource`: `EventSource` chỉ GET và không
 * gắn được header, còn POST /kb/chat cần body + header CSRF.
 *
 * T-36 (ADR-0068): stream đi qua **BFF** (`BASE` = `/bff`), xác thực bằng
 * cookie `HttpOnly` + header CSRF — không còn bearer trong trình duyệt. BFF
 * relay nguyên văn từ core nên hợp đồng frame không đổi.
 *
 * Hợp đồng frame giống `routes_kb_chat._sse_frame`: `event: <name>\ndata: <json>\n\n`.
 * Cho phép NHIỀU dòng `data:` trong một frame (gộp bằng "\n" theo spec SSE) và
 * frame bị cắt ngang giữa hai chunk mạng (buffer tới khi thấy dòng trống).
 */
import { ApiError, dataBase, needsCsrf } from "@/lib/http";
import { CSRF_HEADER, csrfToken, locale } from "@/lib/authToken";
import { transportFetch, usesCsrf } from "@/lib/authTransport";

/** Một frame SSE đã parse. `data` là JSON đã decode, hoặc chuỗi thô nếu không phải JSON. */
export interface SseEvent {
  event: string;
  data: unknown;
  /** Trường `id:` của frame (seq đơn điệu của server) — dùng làm `Last-Event-ID` khi nối lại. */
  id?: string;
}

export interface SseStreamOptions {
  /** Mặc định POST (POST /kb/chat). */
  method?: string;
  body?: unknown;
  /** Hủy stream (đổi hội thoại, unmount, gửi câu mới) — abort được coi là dừng sạch. */
  signal?: AbortSignal;
  /** Header thêm (vd `Last-Event-ID` khi nối lại). */
  headers?: Record<string, string>;
  onEvent: (event: SseEvent) => void;
}

/** Parse một frame SSE. Trả null khi frame không mang dữ liệu (comment/keep-alive). */
export function parseSseFrame(raw: string): SseEvent | null {
  let event = "";
  let id: string | undefined;
  const dataLines: string[] = [];
  for (const line of raw.split(/\r?\n/)) {
    // Dòng rỗng hoặc comment (": keep-alive") không mang dữ liệu.
    if (!line || line.startsWith(":")) continue;
    const sep = line.indexOf(":");
    const field = sep === -1 ? line : line.slice(0, sep);
    let value = sep === -1 ? "" : line.slice(sep + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value;
    else if (field === "data") dataLines.push(value);
    else if (field === "id") id = value;
  }
  if (!event && dataLines.length === 0) return null;
  const text = dataLines.join("\n");
  let data: unknown = text;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      // Không phải JSON → giữ chuỗi thô để caller tự xử (không im lặng mất frame).
      data = text;
    }
  } else {
    data = null;
  }
  return id === undefined ? { event: event || "message", data } : { event: event || "message", data, id };
}

/** Ranh giới frame gần nhất trong buffer ("\n\n" hoặc "\r\n\r\n"). */
function nextBoundary(buf: string): { at: number; len: number } | null {
  const lf = buf.indexOf("\n\n");
  const crlf = buf.indexOf("\r\n\r\n");
  if (lf === -1 && crlf === -1) return null;
  if (crlf !== -1 && (lf === -1 || crlf < lf)) return { at: crlf, len: 4 };
  return { at: lf, len: 2 };
}

function isAbort(err: unknown): boolean {
  return err instanceof DOMException ? err.name === "AbortError" : (err as { name?: string })?.name === "AbortError";
}

/**
 * Mở stream SSE và đẩy từng frame qua `onEvent` tới khi server đóng.
 *
 * Abort (signal) được xử như DỪNG SẠCH: resolve bình thường, không ném — caller
 * đã chủ động hủy thì không có lỗi gì để báo người dùng. Lỗi HTTP (401/403/5xx)
 * vẫn ném `ApiError` để caller hiện thông báo tiếng Việt.
 */
export async function streamSse(path: string, opts: SseStreamOptions): Promise<void> {
  const { method = "POST", body, signal, onEvent } = opts;
  const headers: Record<string, string> = {
    ...opts.headers,
    Accept: "text/event-stream",
    "Accept-Language": locale(),
  };
  if (usesCsrf() && needsCsrf(method)) {
    const token = csrfToken();
    if (token) headers[CSRF_HEADER] = token;
  }
  let payload: string | undefined;
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let res: Response;
  try {
    res = await transportFetch(`${dataBase()}${path}`, {
      method,
      headers,
      body: payload,
      signal,
    });
  } catch (err) {
    if (isAbort(err)) return;
    throw err;
  }
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new ApiError(res.status, res.statusText, text);
  }
  if (!res.body) throw new ApiError(500, "No stream body", "");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (signal?.aborted) return;
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      for (let edge = nextBoundary(buf); edge; edge = nextBoundary(buf)) {
        const frame = parseSseFrame(buf.slice(0, edge.at));
        buf = buf.slice(edge.at + edge.len);
        if (frame) onEvent(frame);
        if (signal?.aborted) return;
      }
    }
    // Frame cuối không có dòng trống kết thúc (server đóng ngay sau `done`).
    const tail = parseSseFrame(buf + decoder.decode());
    if (tail) onEvent(tail);
  } catch (err) {
    if (isAbort(err)) return;
    throw err;
  } finally {
    // cancel() giải phóng kết nối ngay; bỏ qua lỗi vì đây là bước dọn dẹp.
    await reader.cancel().catch(() => undefined);
  }
}

export interface SseSubscribeOptions {
  signal: AbortSignal;
  onEvent: (event: SseEvent) => void;
  /** Bắt đầu sau seq này (vd seq cuối đã có khi trang nạp lại). */
  lastEventId?: string;
  /** Lỗi không nối lại được (401/403/404) — dừng hẳn. */
  onFatal?: (error: ApiError) => void;
  /** Đổi trạng thái kết nối (để hiện "đang nối lại…"). */
  onConnection?: (state: "open" | "retrying") => void;
  /** Trễ tối đa giữa hai lần nối lại (ms). */
  maxDelayMs?: number;
}

/**
 * Nghe một stream GET (sự kiện lượt chạy / phiên dạy) và TỰ NỐI LẠI khi mất kết nối,
 * gửi `Last-Event-ID` = id frame cuối đã nhận ⇒ server phát lại phần còn thiếu theo seq
 * (R-16). Lùi thời gian theo cấp số nhân + jitter (rules §6.6), không ngủ cố định.
 * Dừng khi `signal` abort hoặc lỗi 4xx không phải 408/429 (gọi `onFatal`).
 */
export async function subscribeSse(path: string, opts: SseSubscribeOptions): Promise<void> {
  const { signal, onEvent, onFatal, onConnection, maxDelayMs = 15000 } = opts;
  let lastId = opts.lastEventId;
  for (let attempt = 0; !signal.aborted; attempt += 1) {
    try {
      onConnection?.("open");
      await streamSse(path, {
        method: "GET",
        signal,
        headers: lastId ? { "Last-Event-ID": lastId } : undefined,
        onEvent: (event) => {
          if (event.id !== undefined) lastId = event.id;
          attempt = 0;
          onEvent(event);
        },
      });
    } catch (err) {
      if (err instanceof ApiError && err.status >= 400 && err.status < 500 && err.status !== 408 && err.status !== 429) {
        onFatal?.(err);
        return;
      }
    }
    if (signal.aborted) return;
    onConnection?.("retrying");
    const base = Math.min(maxDelayMs, 500 * 2 ** Math.min(attempt, 6));
    await new Promise<void>((resolve) => {
      const timer = setTimeout(resolve, base / 2 + Math.random() * (base / 2));
      signal.addEventListener("abort", () => { clearTimeout(timer); resolve(); }, { once: true });
    });
  }
}
