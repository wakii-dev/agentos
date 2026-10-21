/**
 * The open teach session, live (spec teach-recorded-workflow-e2e R-1): hydrate
 * from `GET /teach/{id}`, follow `GET /teach/{id}/events` from `last_event_seq`
 * (reconnecting from the last seq seen), and send turns through the existing
 * `POST /teach/{id}/chat` (`teachSend`). Every change goes through
 * `teachLiveReducer` — the one writer of what this panel shows.
 */
import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { onStreamChunk, onStreamEnd, teachEventsSubscribe, teachSend, teachSessionGet } from "../ipc";
import { follow } from "../liveStream";
import { readTeachFrame } from "../teach";
import {
  EMPTY_TEACH,
  type TeachLiveState,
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
};

export function useTeachLive(sessionId: string | null): TeachLive {
  const [state, dispatch] = useReducer(teachLiveReducer, EMPTY_TEACH);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const stream = useRef("");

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

  // One subscription for this door's own turn: Tím's answer streams back here.
  useEffect(() => {
    const chunk = onStreamChunk((piece) => {
      if (!stream.current || piece.stream_id !== stream.current) return;
      const frame = readTeachFrame(piece.text);
      if (!frame) return;
      if (frame.kind === "error" && frame.text) setError(frame.text);
      else if (frame.text && VISIBLE.has(frame.kind)) dispatch({ type: "delta", text: frame.text });
    });
    const end = onStreamEnd((done) => {
      if (!stream.current || done.stream_id !== stream.current) return;
      stream.current = "";
      setBusy(false);
      dispatch({ type: "stream_end" });
      if (done.error) setError(done.error);
    });
    return () => {
      void chunk.then((off) => off());
      void end.then((off) => off());
    };
  }, []);

  const send = useCallback(
    (text: string) => {
      const message = text.trim();
      if (!sessionId || !message || busy) return;
      setBusy(true);
      setError("");
      dispatch({ type: "sent", text: message });
      void teachSend(sessionId, message)
        .then((handle) => {
          stream.current = handle.stream_id;
        })
        .catch((e: unknown) => {
          setBusy(false);
          dispatch({ type: "send_failed" });
          setError(String(e));
        });
    },
    [sessionId, busy],
  );

  return { state, busy, error, send };
}
