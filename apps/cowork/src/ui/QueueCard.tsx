/**
 * "Việc trên máy này" — what the machine is doing and what waits for its browser.
 *
 * One extension serves one job at a time, so a second job waits in a line the
 * host keeps (`job_queue.rs`) instead of failing as `busy`. This card shows
 * that line, and is where a person who has just typed the code a page asked for
 * tells the stopped job to carry on ("Tôi đã nhập xong").
 *
 * Everything it shows comes from the host's own list (`device_queue`): no call
 * to the core, so it is right when the network is not. It re-reads every few
 * seconds, because a job entering or leaving the line raises no event of its own.
 */
import { useCallback, useEffect, useState } from "react";
import { Clock } from "lucide-react";

import { Badge, Button, Card } from "@/components/ui";

import { deviceJobContinue, deviceQueue } from "../ipc";
import { type QueueEntry, describeQueueCounts, describeQueueState, readQueue } from "../machine";

/** How often the list is re-read while the card is on screen. */
export const QUEUE_POLL_MS = 3_000;

export function QueueCard({
  onError = () => {},
  onContinued = () => {},
}: {
  onError?: (message: string) => void;
  /** The person said the code was typed: the notice that asked for it can go. */
  onContinued?: (jobId: string) => void;
} = {}) {
  const [entries, setEntries] = useState<QueueEntry[]>([]);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(() => {
    void deviceQueue()
      .then((payload) => setEntries(readQueue(payload)))
      // The host's own list: failing to read it is not a reason to show a stale
      // line as if it were true.
      .catch(() => setEntries([]));
  }, []);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, QUEUE_POLL_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  const carryOn = (jobId: string) => {
    setBusy(true);
    void deviceJobContinue(jobId)
      .then(() => {
        onContinued(jobId);
        refresh();
      })
      .catch((e: unknown) => onError(String(e)))
      .finally(() => setBusy(false));
  };

  if (entries.length === 0) {
    return null;
  }
  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-sm font-semibold text-ink">Việc trên máy này</h3>
        <span data-testid="queue-counts">
          <Badge className="bg-status-info-bg text-status-info">{describeQueueCounts(entries)}</Badge>
        </span>
      </div>
      {/* The shared Card does not pass `data-testid` through, so the hook is on the list. */}
      <ul data-testid="queue-card" className="mt-3 flex flex-col gap-2">
        {entries.map((entry) => (
          <li
            key={entry.job_id}
            data-testid={`queue-${entry.job_id}`}
            data-state={entry.state}
            className="flex items-center justify-between gap-3 rounded-xl border border-line bg-card-2 px-3 py-2"
          >
            <span className="text-xs text-muted">
              <b className="block text-[12.5px] font-semibold text-ink">{entry.label}</b>
              {entry.state === "waiting" && <Clock className="mr-1 inline h-3 w-3 align-[-2px]" aria-hidden="true" />}
              {entry.waiting_for_person
                ? "Trang đang hỏi mã xác nhận. Cowork không đọc, không lưu mã."
                : (entry.site ?? "")}
            </span>
            <span className="flex shrink-0 items-center gap-2">
              <Badge
                className={
                  entry.waiting_for_person
                    ? "bg-status-warn-bg text-status-warn"
                    : entry.state === "running"
                      ? "bg-status-ok-bg text-status-ok"
                      : "bg-card text-muted"
                }
              >
                {describeQueueState(entry)}
              </Badge>
              {entry.waiting_for_person && (
                <Button
                  className="px-3 py-1 text-xs"
                  data-testid={`queue-continue-${entry.job_id}`}
                  disabled={busy}
                  onClick={() => carryOn(entry.job_id)}
                >
                  Tôi đã nhập xong
                </Button>
              )}
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-muted">
        Máy làm từng việc một trên trình duyệt. Việc đến sau xếp hàng chờ; chờ quá 10 phút thì dừng
        và hiện nút “Chạy lại”.
      </p>
    </Card>
  );
}
