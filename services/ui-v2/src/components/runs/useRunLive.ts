/**
 * Nghe `/runs/{run_id}/events` cho trang lượt chạy (R-16): tự nối lại bằng
 * `Last-Event-ID` (`lib/sse.ts::subscribeSse`), kết nối đầu đọc từ đầu lượt
 * (`RUN_STREAM_FROM_START`), áp từng frame qua reducer thuần `applyRunFrame` (bỏ frame
 * seq cũ trong cùng một kết nối). `run_result` ⇒ làm mới tóm tắt + chi tiết lượt.
 */
import { useEffect, useReducer, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { subscribeSse, type SseEvent } from "@/lib/sse";
import {
  EMPTY_LIVE, RUN_STREAM_FROM_START, applyRunFrame, startRunEpoch, type RunLiveState,
} from "@/components/runs/runLiveModel";

export type LiveConnection = "idle" | "open" | "retrying" | "closed";

export function useRunLive(runId: string, enabled: boolean): { live: RunLiveState; connection: LiveConnection } {
  const qc = useQueryClient();
  const [live, dispatch] = useReducer(
    (state: RunLiveState, action: SseEvent | "epoch") => (action === "epoch" ? startRunEpoch(state) : applyRunFrame(state, action)),
    EMPTY_LIVE,
  );
  const [connection, setConnection] = useState<LiveConnection>("idle");

  useEffect(() => {
    if (!enabled || !runId) return undefined;
    const ctrl = new AbortController();
    void subscribeSse(`/runs/${encodeURIComponent(runId)}/events`, {
      signal: ctrl.signal,
      // Mở trang / F5 ⇒ đọc lại từ đầu (UI-2); nối lại ⇒ `subscribeSse` gửi id cuối đã nhận.
      lastEventId: RUN_STREAM_FROM_START,
      onConnection: (state) => {
        if (state === "open") dispatch("epoch"); // UI-1: seq chỉ có nghĩa trong một kết nối
        setConnection(state);
      },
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
