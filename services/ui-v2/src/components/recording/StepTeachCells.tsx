/**
 * Phần riêng của host `teach` trong `StepEditorTable` (R-3 · R-4 · R-5): gợi ý nhiễu
 * tất định, đọc/ghi từng bước, điểm gửi tường minh, và "Đánh dấu là tham số".
 * Chỉ hiển thị + phát sự kiện — biến đổi ở `stepEditorModel.ts` / `paramSchemaModel.ts`.
 */
import { Badge } from "@/components/ui";
import { stepActionLabel } from "@/lib/recordingApi";
import { NOISE_REASON_LABELS, type NoiseReason, type RecordingEffect } from "@/lib/recordingStepsApi";
import type { TeachStep } from "@/components/recording/stepEditorModel";

const SELECT_CLS =
  "rounded-lg border border-line bg-card-2 px-2 py-1.5 text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60";
const LINK_BTN_CLS =
  "rounded-lg border border-line px-2 py-1 text-xs text-ink transition hover:border-accent disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

/** Bước có giá trị đem làm tham số được: ô nhập/chọn, hoặc mở trang (URL). */
export function canBeParam(step: TeachStep): boolean {
  if (step.sensitive) return false;
  if (step.action === "navigate" || step.action === "goto") return !!step.url;
  return typeof step.value === "string" && step.value !== "";
}

export interface StepTeachCellsProps {
  step: TeachStep;
  index: number;
  /** `seq` → lý do gợi ý nhiễu (`GET …/steps` → `suggestions`). */
  noise?: Map<number, NoiseReason>;
  /** Điểm gửi server đã tính cho phiên bản ĐÃ LƯU (`submit_seq`). */
  submitSeq?: number | null;
  /** Nhãn tham số đang gắn vào bước (theo seq), nếu có. */
  paramLabelOf?: (seq: number) => string | undefined;
  onEffectChange: (id: string, effect: RecordingEffect) => void;
  onToggleSubmit: (id: string) => void;
  onMarkParam?: (step: TeachStep) => void;
  readOnly?: boolean;
}

export function StepTeachCells({
  step, index, noise, submitSeq, paramLabelOf, onEffectChange, onToggleSubmit, onMarkParam, readOnly,
}: StepTeachCellsProps) {
  const reason = noise?.get(step.seq);
  const paramLabel = paramLabelOf?.(step.seq);
  const isSubmit = step.submits || submitSeq === step.seq;
  const shown = step.action === "navigate" || step.action === "goto" ? step.url : step.value;
  return (
    <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:gap-3">
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge className="bg-line-soft text-muted">{stepActionLabel(step.action)}</Badge>
          {step.sensitive && <Badge className="bg-status-warn-bg text-status-warn">Nhạy cảm</Badge>}
          {reason && <Badge className="bg-status-warn-bg text-status-warn">Có vẻ là nhiễu: {NOISE_REASON_LABELS[reason]}</Badge>}
          {isSubmit && <Badge className="bg-status-err-bg text-status-err">Điểm gửi</Badge>}
          {paramLabel && <Badge className="bg-status-info-bg text-status-info">Tham số: {paramLabel}</Badge>}
        </div>
        <span className="truncate text-xs text-ink">{step.description_auto || `Bước ${index + 1}`}</span>
        {shown && !step.sensitive && <span className="truncate font-mono text-[11px] text-muted">{shown}</span>}
      </div>

      <label className="flex items-center gap-1.5 text-xs text-muted">
        <span>Loại</span>
        <select
          className={SELECT_CLS}
          value={step.effect ?? "write"}
          disabled={readOnly}
          aria-label={`Loại thao tác của bước ${index + 1}`}
          onChange={(e) => onEffectChange(step._id, e.target.value as RecordingEffect)}
        >
          <option value="read">Chỉ đọc</option>
          <option value="write">Ghi / gửi</option>
        </select>
      </label>

      <button
        type="button"
        className={LINK_BTN_CLS}
        disabled={readOnly}
        aria-pressed={!!step.submits}
        aria-label={`${step.submits ? "Bỏ đánh dấu" : "Đánh dấu"} bước ${index + 1} là bước gửi`}
        onClick={() => onToggleSubmit(step._id)}
      >
        {step.submits ? "Bỏ bước gửi" : "Là bước gửi"}
      </button>

      {onMarkParam && (
        <button
          type="button"
          className={LINK_BTN_CLS}
          disabled={readOnly || !!paramLabel || !canBeParam(step)}
          aria-label={`Đánh dấu giá trị bước ${index + 1} là tham số`}
          onClick={() => onMarkParam(step)}
        >
          Là tham số
        </button>
      )}
    </div>
  );
}
