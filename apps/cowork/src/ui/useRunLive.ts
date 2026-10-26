/**
 * One shift, live (spec teach-recorded-workflow-e2e R-16): follow
 * `GET /runs/{run_id}/events` through the host (`runs_subscribe`), resuming from
 * the last event id after a drop, and fold every event with `applyRunEvent`.
 *
 * "Tôi đã đăng nhập" goes to the SAME route the Portal uses —
 * `POST /devices/jobs/{job_id}/retry` (`deviceJobRetry`) — so whichever door
 * presses it, the server's `run.login_resolved` closes the box in both.
 */
import { useCallback, useEffect, useReducer, useState } from "react";

import type { ErrorRecoveryCard, RunResultCard } from "../cards";
import { deviceJobRetry, runSummaryGet, runsSubscribe } from "../ipc";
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
  resume(wait: AwaitingLoginEvent): void;
};

export function useRunLive(runId: string): RunLive {
  const [state, dispatch] = useReducer(reducer, runId, emptyRun);
  const [card, setCard] = useState<RunResultCard | null>(null);
  const [recovery, setRecovery] = useState<ErrorRecoveryCard | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    dispatch({ type: "reset", runId });
    setCard(null);
    setRecovery(null);
    setError("");
    const sub = follow(
      (last) => runsSubscribe(runId, last),
      (sse) => {
        const event = readRunEvent(sse);
        if (event) dispatch({ type: "event", event });
      },
      {
        lastEventId: RUN_STREAM_FROM_START,
        onError: (e: unknown) => setError(`Mất kết nối lượt chạy, đang nối lại… (${String(e)})`),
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

  return { state, card, recovery, error, resume };
}
