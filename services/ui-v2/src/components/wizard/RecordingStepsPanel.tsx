import type { RecordingStep } from "@/lib/types";
import type { StreamStatus } from "@/lib/useBrowserStream";
import { Button, Card, Badge } from "@/components/ui";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.recording-steps-panel.title", defaultMessage: "Các bước đã ghi", description: "Tiêu đề danh sách bước đã ghi" },
  empty: { id: "teach.recording-steps-panel.empty", defaultMessage: "Bắt đầu tương tác với trình duyệt để ghi bước…", description: "Chưa có bước nào được ghi" },
  sensitive: { id: "teach.recording-steps-panel.sensitive", defaultMessage: "Nhạy cảm", description: "Huy hiệu bước chứa dữ liệu nhạy cảm" },
  discard: { id: "teach.recording-steps-panel.discard", defaultMessage: "Hủy", description: "Nút hủy bản ghi" },
  stop: { id: "teach.recording-steps-panel.stop", defaultMessage: "Dừng & xem lại", description: "Nút dừng ghi và xem lại" },
});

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
          <h2 className="text-sm font-semibold text-ink">{t(MSG.title)}</h2>
          <Badge className={cn(
            status === "connected" ? "bg-status-ok-bg text-status-ok"
              : status === "connecting" ? "bg-status-info-bg text-status-info"
              : "bg-line-soft text-muted",
          )}>{statusLabel}</Badge>
        </div>
        {steps.length === 0 ? (
          <p className="text-xs text-muted">{t(MSG.empty)}</p>
        ) : (
          <ul className="space-y-2" role="list">
            {steps.map((step) => (
              <li key={step.seq} className="flex items-start gap-2 border-b border-line-soft pb-2 text-xs">
                <span className="w-5 shrink-0 font-mono text-muted">{step.seq}</span>
                <span className="flex-1 text-ink" data-i18n="user-content">{step.description_auto}</span>
                {step.sensitive && (
                  <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.sensitive)}</Badge>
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
        >{t(MSG.discard)}</Button>
        <Button
          variant="danger"
          disabled={status === "disconnected" || !canStop}
          onClick={onStop}
        >{t(MSG.stop)}</Button>
      </div>
    </div>
  );
}
