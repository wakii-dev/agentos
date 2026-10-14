import type { RecordingStep } from "@/lib/types";
import type { StreamStatus } from "@/lib/useBrowserStream";
import { Button, Card, Badge } from "@/components/ui";
import { cn } from "@/lib/format";

export interface RecordingStepsPanelProps {
  steps: RecordingStep[];
  status: StreamStatus;
  statusLabel: string;
  /** Nút "Dừng & xem lại" chỉ bật khi đã có recordingId. */
  canStop: boolean;
  onDiscard: () => void;
  onStop: () => void;
}

/**
 * Cột phải màn ghi (phase "live"): danh sách bước đã ghi + nút Hủy / Dừng. Tách khỏi
 * RecordingStudio để giữ mỗi file component < 300 LOC (code-health guardrail). Presentational
 * thuần — state + handler do RecordingStudio sở hữu.
 */
export function RecordingStepsPanel({
  steps,
  status,
  statusLabel,
  canStop,
  onDiscard,
  onStop,
}: RecordingStepsPanelProps) {
  return (
    <div className="flex flex-[3] flex-col gap-4">
      <Card className="min-h-0 flex-1">
        <div className="mb-3 flex items-center gap-2">
          <h2 className="text-sm font-semibold text-ink">Các bước đã ghi</h2>
          <Badge className={cn(
            status === "connected" ? "bg-status-ok-bg text-status-ok"
              : status === "connecting" ? "bg-status-info-bg text-status-info"
              : "bg-line-soft text-muted",
          )}>{statusLabel}</Badge>
        </div>
        {steps.length === 0 ? (
          <p className="text-xs text-muted">Bắt đầu tương tác với trình duyệt để ghi bước…</p>
        ) : (
          <ul className="space-y-2" role="list">
            {steps.map((step) => (
              <li key={step.seq} className="flex items-start gap-2 border-b border-line-soft pb-2 text-xs">
                <span className="w-5 shrink-0 font-mono text-muted">{step.seq}</span>
                <span className="flex-1 text-ink">{step.description_auto}</span>
                {step.sensitive && (
                  <Badge className="bg-status-warn-bg text-status-warn">Nhạy cảm</Badge>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <div className="flex flex-wrap gap-2">
        <Button
          variant="ghost"
          disabled={status === "disconnected"}
          onClick={onDiscard}
        >Hủy</Button>
        <Button
          variant="danger"
          disabled={status === "disconnected" || !canStop}
          onClick={onStop}
        >Dừng &amp; xem lại</Button>
      </div>
    </div>
  );
}
