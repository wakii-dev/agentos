/**
 * One shift, live (spec teach-recorded-workflow-e2e R-16): follow
 * `GET /runs/{run_id}/events` through the host (`runs_subscribe`), resuming from
 * the last event id after a drop, and fold every event with `applyRunEvent`.
 *
 * "Tôi đã đăng nhập" goes to the SAME route the Portal uses —
 * `POST /devices/jobs/{job_id}/retry` (`deviceJobRetry`) — so whichever door
 * presses it, the server's `run.login_resolved` closes the box in both.
 */
import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import type { ErrorRecoveryCard, RunResultCard } from "../cards";
import { deviceJobRetry, runActivityGet, runSummaryGet, runsSubscribe } from "../ipc";
import { follow } from "../liveStream";
import {
  type AwaitingLoginEvent,
  type RunLiveEvent,
  type RunLiveState,
  RUN_STREAM_FROM_START,
  applyRunEvent,
  emptyRun,
  markResumeSent,
  readRunEvent,
  summaryCard,
  summaryRecovery,
} from "../runLive";

/** The line about the current step is asked for again this often, and soon after an event. */
export const ACTIVITY_MS = 10_000;
const AFTER_EVENT_MS = 1_000;
/** The server will not show this run to this account (#3345): not a dropped connection. */
const REFUSED = /\bstatus_40[34]\b/;
export const REFUSED_TEXT =
  "Tài khoản đang đăng nhập không xem được diễn biến của lượt chạy này. Đây không phải lỗi của lượt chạy.";

type Action =
  | { readonly type: "reset"; readonly runId: string }
  | { readonly type: "event"; readonly event: RunLiveEvent }
  | { readonly type: "resume_sent"; readonly wait: AwaitingLoginEvent };

function reducer(state: RunLiveState, action: Action): RunLiveState {
  switch (action.type) {
    case "reset":
      return emptyRun(action.runId);
    case "event":
      return applyRunEvent(state, action.event);
    case "resume_sent":
      return markResumeSent(state, action.wait);
  }
}

export type RunLive = {
  readonly state: RunLiveState;
  readonly card: RunResultCard | null;
  /** The summary's `error_recovery` card (a page-read run that left failed rows). */
  readonly recovery: ErrorRecoveryCard | null;
  readonly error: string;
  /** What the run is doing now, in the server's words; "" = nothing to say. */
  readonly doing: string;
  /** Where and why a failed run stopped, in the server's words; `null` = not answered yet. */
  readonly failure: string | null;
  /** The server refuses this run to this account: nothing more will come. */
  readonly refused: boolean;
  resume(wait: AwaitingLoginEvent): void;
};

export function useRunLive(runId: string): RunLive {
  const [state, dispatch] = useReducer(reducer, runId, emptyRun);
  const [card, setCard] = useState<RunResultCard | null>(null);
  const [recovery, setRecovery] = useState<ErrorRecoveryCard | null>(null);
  const [error, setError] = useState("");
  const [doing, setDoing] = useState("");
  const [failure, setFailure] = useState<string | null>(null);
  const [refused, setRefused] = useState(false);
  const askSoon = useRef<() => void>(() => {});

  const over = state.phase !== null && state.phase !== "running" && state.phase !== "pending";
  useEffect(() => {
    setDoing("");
    if (over || refused) return;
    let live = true;
    let soon: number | undefined;
    let asked = 0;
    let shown = 0;
    /** An answer older than the one on screen changes nothing. */
    const show = (mine: number, text: string) => {
      if (!live || mine < shown) return;
      shown = mine;
      setDoing(text);
    };
    const ask = () => {
      const mine = ++asked;
      void runActivityGet(runId)
        .then((answer) => {
          const text = (answer as { text?: unknown } | null)?.text;
          show(mine, typeof text === "string" ? text : "");
        })
        .catch(() => show(mine, ""));  // no line rather than an old one
    };
    // At most once per AFTER_EVENT_MS, however fast the events come.
    askSoon.current = () => {
      soon ??= window.setTimeout(() => { soon = undefined; ask(); }, AFTER_EVENT_MS);
    };
    ask();
    const timer = window.setInterval(ask, ACTIVITY_MS);
    return () => {
      live = false;
      askSoon.current = () => {};
      window.clearTimeout(soon);
      window.clearInterval(timer);
    };
  }, [over, refused, runId]);

  const failed = state.phase === "failed";
  useEffect(() => {
    setFailure(null);
    if (!failed) return;
    let live = true;
    let again: number | undefined;
    const ask = (triesLeft: number) => {
      void runActivityGet(runId)
        .then((answer) => {
          const text = (answer as { text?: unknown } | null)?.text;
          if (live) setFailure(typeof text === "string" ? text : "");
        })
        .catch(() => {
          if (!live) return;
          if (triesLeft === 0) setFailure("");
          else again = window.setTimeout(() => ask(triesLeft - 1), AFTER_EVENT_MS);
        });
    };
    ask(2);
    return () => {
      live = false;
      window.clearTimeout(again);
    };
  }, [failed, runId]);

  useEffect(() => {
    dispatch({ type: "reset", runId });
    setCard(null);
    setRecovery(null);
    setError("");
    setRefused(false);
    const refuses = (e: unknown) => REFUSED.test(String(e));
    const sub = follow(
      (last) => runsSubscribe(runId, last),
      (sse) => {
        const event = readRunEvent(sse);
        if (event) dispatch({ type: "event", event });
        askSoon.current();
      },
      {
        lastEventId: RUN_STREAM_FROM_START,
        isFinal: refuses,
        onError: (e: unknown) => {
          setRefused(refuses(e));
          setError(refuses(e) ? REFUSED_TEXT : `Mất kết nối lượt chạy, đang nối lại… (${String(e)})`);
        },
      },
    );
    return () => sub.stop();
  }, [runId]);

  // The summary is ready: read the numbers behind it once.
  const ready = state.result?.run_id === runId;
  useEffect(() => {
    if (!ready) return;
    let live = true;
    void runSummaryGet(runId)
      .then((summary) => {
        if (!live) return;
        setCard(summaryCard(summary));
        setRecovery(summaryRecovery(summary));
      })
      .catch((e: unknown) => live && setError(String(e)));
    return () => {
      live = false;
    };
  }, [ready, runId]);

  const resume = useCallback((wait: AwaitingLoginEvent) => {
    if (!wait.job_id) return;
    setError("");
    void deviceJobRetry(wait.job_id)
      .then(() => dispatch({ type: "resume_sent", wait }))
      .catch((e: unknown) => setError(String(e)));
  }, []);

  return { state, card, recovery, error, doing, failure, refused, resume };
}
