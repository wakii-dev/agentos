/**
 * Phần SỐNG của trang lượt chạy (R-16): tiến độ từng lượt map i/N kèm nhãn dòng và
 * trạng thái, các ô chờ đăng nhập (nút "Tôi đã đăng nhập"), trạng thái kết nối stream.
 * Dữ liệu từ `useRunLive` (một stream, thứ tự theo seq, nối lại bằng Last-Event-ID).
 */
import { Badge, Card } from "@/components/ui";
import { LoginWaitCard } from "@/components/runs/LoginWaitCard";
import { MAP_STATUS_LABELS, mapRows, type RunLiveState } from "@/components/runs/runLiveModel";
import type { LiveConnection } from "@/components/runs/useRunLive";

export function RunLiveView({ live, connection, workflowId }: {
  live: RunLiveState;
  connection: LiveConnection;
  workflowId: string | null;
}) {
  const maps = Object.entries(live.maps);
  if (maps.length === 0 && live.waits.length === 0 && connection !== "retrying") return null;
  return (
    <Card className="mb-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="font-semibold text-ink">Đang chạy</h2>
        {connection === "retrying" && <Badge className="bg-status-warn-bg text-status-warn">Mất kết nối — đang nối lại…</Badge>}
      </div>

      {live.waits.length > 0 && (
        <div className="mb-4 flex flex-col gap-2">
          {live.waits.map((wait) => (
            <LoginWaitCard key={`${wait.step_id}|${wait.profile_key ?? ""}`} wait={wait} workflowId={workflowId} />
          ))}
        </div>
      )}

      {maps.map(([stepId, map]) => {
        const rows = mapRows(map, stepId);
        const done = rows.filter((r) => r.status === "ok").length;
        return (
          <section key={stepId} aria-label={`Các lượt của bước ${stepId}`} className="mb-3 last:mb-0">
            <p className="mb-2 text-sm text-muted">Bước lặp <span className="font-mono text-xs">{stepId}</span> — xong {done}/{map.total} lượt</p>
            <ol className="flex flex-col divide-y divide-line-soft rounded-xl border border-line">
              {rows.map((row) => {
                const st = MAP_STATUS_LABELS[row.status] ?? MAP_STATUS_LABELS.pending;
                return (
                  <li key={row.index} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                    <span className="text-ink">
                      <span className="mr-2 font-mono text-xs text-muted">{row.index + 1}/{map.total}</span>
                      {row.row_label || `Lượt ${row.index + 1}`}
                    </span>
                    <Badge className={st.cls}>{st.text}</Badge>
                  </li>
                );
              })}
            </ol>
          </section>
        );
      })}
    </Card>
  );
}
