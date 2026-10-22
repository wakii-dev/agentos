/**
 * Nghe sự kiện sống của phiên dạy và đưa chúng vào `teachReducer` (spec
 * `teach-recorded-workflow-e2e` R-1 · D-13).
 *
 * Không giữ state: mỗi sự kiện ⇒ MỘT `dispatch({type: "LIVE_EVENT"})` (INV-1 — reducer là
 * writer duy nhất, luật hợp nhất ở `teachLiveReducer`). Việc I/O còn lại là phản ứng với
 * hai bộ đếm reducer đặt ra: `reloadNonce` ⇒ nạp lại bản nháp (rồi `HYDRATE`),
 * `recordingsNonce` ⇒ nạp lại danh sách bản ghi của phiên.
 *
 * Mở stream MỘT lần mỗi lần gắn, từ seq mà bản nháp vừa nạp đã phản ánh (`last_event_seq`):
 * mọi thứ trước đó đã nằm trong bản nháp, và "lần chạy thử mới nhất" của từng bước đọc từ
 * `GET /devices/test-replays?teach_session_id=` (`useTeachDeviceSteps`) — không phát lại cả
 * lịch sử sự kiện từ seq 0 nữa. Nối lại sau đó đi từ seq lớn nhất đã thấy (`lib/sse.ts`).
 */
import { useEffect, useRef, type Dispatch } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { subscribeTeachEvents } from "@/lib/teachEventsApi";
import type { TeachAction } from "@/components/teach/teachReducer";
import type { TeachSyncState } from "@/components/teach/teachLiveReducer";

export function useTeachEvents(input: {
  sessionId: string | null;
  /** Bản nháp đã nạp ít nhất một lần ⇒ đã biết seq nó phản ánh (tránh coi sự kiện cũ là mới). */
  hydrated: boolean;
  sync: TeachSyncState;
  dispatch: Dispatch<TeachAction>;
}): void {
  const { sessionId, hydrated, sync, dispatch } = input;
  const queryClient = useQueryClient();
  const firstRender = useRef({ reload: sync.reloadNonce, recordings: sync.recordingsNonce });
  // Seq đã áp, đọc ĐÚNG lúc mở stream (không mở lại stream mỗi khi seq tăng).
  const appliedSeq = useRef(sync.lastSeq);
  useEffect(() => { appliedSeq.current = sync.lastSeq; }, [sync.lastSeq]);

  useEffect(() => {
    if (!sessionId || !hydrated) return undefined;
    return subscribeTeachEvents(sessionId, {
      fromSeq: appliedSeq.current,
      onEvent: (event) => dispatch({ type: "LIVE_EVENT", event }),
      onClosed: (reason) => dispatch({ type: "LIVE_CLOSED", reason }),
    });
  }, [sessionId, hydrated, dispatch]);

  useEffect(() => {
    if (sync.reloadNonce === firstRender.current.reload) return;
    void queryClient.invalidateQueries({ queryKey: ["teach", "draft", sessionId] });
  }, [sync.reloadNonce, queryClient, sessionId]);

  useEffect(() => {
    if (sync.recordingsNonce === firstRender.current.recordings) return;
    void queryClient.invalidateQueries({ queryKey: ["teach", "device-recordings", sessionId] });
  }, [sync.recordingsNonce, queryClient, sessionId]);
}
