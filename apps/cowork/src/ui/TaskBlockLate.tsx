/**
 * A run that outlived its chat turn (spec cowork-chat-sessions R-3): the chat
 * relay window closed while the run was still going, so the task block follows
 * the run's own event stream the way "Lượt chạy" does — `useRunLive`
 * (`runs_subscribe` + `run_summary_get`), no second client — and hands what it
 * learns to the chat (`settleRun`), which flips the block to done in place.
 * Draws nothing.
 */
import { useEffect } from "react";

import type { LateRun } from "./useCoworkChat";
import { useRunLive } from "./useRunLive";

export function LateRunWatch({ runId, onSettle }: {
  runId: string;
  onSettle: (runId: string, update: LateRun) => void;
}) {
  const { state, card, recovery } = useRunLive(runId);
  const phase = state.phase;
  useEffect(() => {
    if (phase === null && card === null && recovery === null) return;
    onSettle(runId, { phase, result: card, recovery });
  }, [card, onSettle, phase, recovery, runId]);
  return null;
}
