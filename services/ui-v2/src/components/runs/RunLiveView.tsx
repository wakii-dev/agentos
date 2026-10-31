/**
 * Phần SỐNG của trang lượt chạy (R-16): tiến độ từng lượt map i/N kèm nhãn dòng và
 * trạng thái, các ô chờ đăng nhập (nút "Tôi đã đăng nhập"), trạng thái kết nối stream.
 * Dữ liệu từ `useRunLive` (một stream, thứ tự theo seq, nối lại bằng Last-Event-ID).
 */
import { Badge, Card } from "@/components/ui";
import { LoginWaitCard } from "@/components/runs/LoginWaitCard";
import { MAP_STATUS_LABELS, mapRows, type RunLiveState } from "@/components/runs/runLiveModel";
import type { LiveConnection } from "@/components/runs/useRunLive";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "work.runs.live.title", defaultMessage: "Đang chạy", description: "Tiêu đề thẻ phần sống của ca làm" },
  reconnecting: { id: "work.runs.live.reconnecting", defaultMessage: "Mất kết nối — đang nối lại…", description: "Huy hiệu khi stream sự kiện mất kết nối" },
  mapSection: { id: "work.runs.live.map-section", defaultMessage: "Các lượt của bước {step}", description: "aria-label nhóm các lượt lặp của một bước; {step} = mã bước" },
  mapProgress: { id: "work.runs.live.map-progress", defaultMessage: "Bước lặp <code>{step}</code> — xong {done}/{total} lượt", description: "Tiến độ bước lặp; <code> bọc mã bước, {done}/{total} = số lượt xong / tổng" },
  rowFallback: { id: "work.runs.live.row-fallback", defaultMessage: "Lượt {n}", description: "Nhãn một lượt lặp khi không có nhãn dòng; {n} = số thứ tự" },
});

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
        <h2 className="font-semibold text-ink">{t(MSG.title)}</h2>
        {connection === "retrying" && <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.reconnecting)}</Badge>}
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
          <section key={stepId} aria-label={t(MSG.mapSection, { step: stepId })} className="mb-3 last:mb-0">
            <p className="mb-2 text-sm text-muted">
              {tNode(MSG.mapProgress, {
                step: stepId, done, total: map.total,
                code: (chunks) => <span className="font-mono text-xs">{chunks}</span>,
              })}
            </p>
            <ol className="flex flex-col divide-y divide-line-soft rounded-xl border border-line">
              {rows.map((row) => {
                const st = MAP_STATUS_LABELS[row.status] ?? MAP_STATUS_LABELS.pending;
                return (
                  <li key={row.index} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                    <span className="text-ink">
                      <span className="mr-2 font-mono text-xs text-muted">{row.index + 1}/{map.total}</span>
                      {row.row_label || t(MSG.rowFallback, { n: row.index + 1 })}
                    </span>
                    <Badge className={st.cls}>{t(st.text)}</Badge>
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
