/**
 * The open teach session, live (spec teach-recorded-workflow-e2e R-1): hydrate
 * from `GET /teach/{id}`, follow `GET /teach/{id}/events` from `last_event_seq`
 * (reconnecting from the last seq seen), and send turns through the existing
 * `POST /teach/{id}/chat` (`teachSend`). Every change goes through
 * `teachLiveReducer` — the one writer of what this panel shows.
 *
 * This door's own turn runs through `liveStream.followOnce`: listeners attached
 * BEFORE `teachSend`, chunks that beat the handle queued, text buffered across
 * chunks. The host spawns the relay before it returns the handle, so a fast
 * reply (or its end frame) can arrive first — dropping those lost the start of
 * Tím's answer or left Send disabled (review CW-1).
 */
import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { teachEventsSubscribe, teachSend, teachSessionGet } from "../ipc";
import { follow, followOnce } from "../liveStream";
import { teachFrameOf } from "../teach";
import {
  EMPTY_TEACH,
  type TeachLiveState,
  type TeachSessionDetail,
  readTeachDetail,
  readTeachEvent,
  teachLiveReducer,
} from "../teachLive";

/** Frames a person reads; the rest move the draft server-side. */
const VISIBLE = new Set(["delta", "ask_user", "message"]);

export type TeachLive = {
  readonly state: TeachLiveState;
  readonly busy: boolean;
  readonly error: string;
  send(text: string): void;
  /** Re-read the draft from the server (after a propose) — same `load`, one reducer.
   * Trả về detail để caller đọc ngay (vd đếm bước vừa dựng), không chờ re-render. */
  reload(): Promise<TeachSessionDetail | null>;
};

export function useTeachLive(sessionId: string | null): TeachLive {
  const [state, dispatch] = useReducer(teachLiveReducer, EMPTY_TEACH);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const load = useCallback(
    (id: string) =>
      teachSessionGet(id).then((payload) => {
        const detail = readTeachDetail(payload);
        if (!detail) throw new Error("Không đọc được phiên dạy việc.");
        dispatch({ type: "hydrate", detail });
        return detail;
      }),
    [],
  );

  // Open: hydrate first, then follow the events from the seq the state already holds.
  useEffect(() => {
    dispatch({ type: "close" });
    setError("");
    if (!sessionId) return;
    let sub: { stop(): void } | null = null;
    let live = true;
    void load(sessionId)
      .then((detail) => {
        if (!live) return;
        sub = follow(
          (last) => teachEventsSubscribe(sessionId, last),
          (sse) => {
            const event = readTeachEvent(sse);
            if (event) dispatch({ type: "event", event });
          },
          {
            lastEventId: String(detail.last_event_seq),
            onError: (e: unknown) => setError(`Mất kết nối đồng bộ phiên, đang nối lại… (${String(e)})`),
          },
        );
      })
      .catch((e: unknown) => setError(String(e)));
    return () => {
      live = false;
      sub?.stop();
    };
  }, [sessionId, load]);

  // A draft change from either door: reload what is shown (no diff is shipped).
  const tick = state.reloadTick;
  useEffect(() => {
    if (sessionId && tick > 0) void load(sessionId).catch((e: unknown) => setError(String(e)));
  }, [sessionId, tick, load]);

  const send = useCallback(
    (text: string) => {
      const message = text.trim();
      if (!sessionId || !message || busy) return;
      setBusy(true);
      setError("");
      dispatch({ type: "sent", text: message });
      let opened = false;
      void followOnce(
        () =>
          teachSend(sessionId, message).then((handle) => {
            opened = true;
            return handle;
          }),
        (sse) => {
          if (!mounted.current) return;
          const frame = teachFrameOf(sse.event, sse.data);
          if (!frame) return;
          if (frame.kind === "error" && frame.text) setError(frame.text);
          else if (frame.text && VISIBLE.has(frame.kind)) dispatch({ type: "delta", text: frame.text });
        },
      )
        .then(() => {
          if (mounted.current) dispatch({ type: "stream_end" });
        })
        .catch((e: unknown) => {
          if (!mounted.current) return;
          // Never opened ⇒ the turn did not go out; opened ⇒ the answer broke off.
          dispatch({ type: opened ? "stream_end" : "send_failed" });
          setError(String(e));
        })
        .finally(() => {
          if (mounted.current) setBusy(false);
        });
    },
    [sessionId, busy],
  );

  // After a propose (or any server-side draft change this door triggers), re-read
  // the draft through the SAME `load` → one reducer, no second state path.
  const reload = useCallback(async (): Promise<TeachSessionDetail | null> => {
    if (!sessionId) return null;
    try {
      return await load(sessionId);
    } catch (e: unknown) {
      setError(String(e));
      return null;
    }
  }, [sessionId, load]);

  return { state, busy, error, send, reload };
}
