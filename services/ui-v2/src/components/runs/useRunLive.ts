/**
 * Nghe `/runs/{run_id}/events` cho trang lượt chạy (R-16): tự nối lại bằng
 * `Last-Event-ID` (`lib/sse.ts::subscribeSse`), áp từng frame qua reducer thuần
 * `applyRunFrame` (bỏ frame seq cũ). `run_result` ⇒ làm mới tóm tắt + chi tiết lượt.
 */
import { useEffect, useReducer, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { subscribeSse, type SseEvent } from "@/lib/sse";
import { EMPTY_LIVE, applyRunFrame, type RunLiveState } from "@/components/runs/runLiveModel";

export type LiveConnection = "idle" | "open" | "retrying" | "closed";

export function useRunLive(runId: string, enabled: boolean): { live: RunLiveState; connection: LiveConnection } {
  const qc = useQueryClient();
  const [live, dispatch] = useReducer((state: RunLiveState, frame: SseEvent) => applyRunFrame(state, frame), EMPTY_LIVE);
  const [connection, setConnection] = useState<LiveConnection>("idle");

  useEffect(() => {
    if (!enabled || !runId) return undefined;
    const ctrl = new AbortController();
    void subscribeSse(`/runs/${encodeURIComponent(runId)}/events`, {
      signal: ctrl.signal,
      onConnection: setConnection,
      onFatal: () => setConnection("closed"),
      onEvent: (frame) => {
        dispatch(frame);
        const kind = (frame.data as { event?: unknown } | null)?.event ?? frame.event;
        if (kind === "run_result") {
          void qc.invalidateQueries({ queryKey: ["run-summary", runId] });
          void qc.invalidateQueries({ queryKey: ["run", runId] });
        }
      },
    });
    return () => ctrl.abort();
  }, [runId, enabled, qc]);

  return { live, connection };
}
