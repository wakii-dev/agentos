/**
 * Phần riêng của host `teach` trong `StepEditorTable` (R-3 · R-4 · R-5): gợi ý nhiễu
 * tất định, đọc/ghi từng bước, điểm gửi tường minh, và "Đánh dấu là tham số".
 * Chỉ hiển thị + phát sự kiện — biến đổi ở `stepEditorModel.ts` / `paramSchemaModel.ts`.
 */
import { Badge } from "@/components/ui";
import { SCREENSHOT_ACTION, stepActionLabel } from "@/lib/recordingApi";
import { NOISE_REASON_LABELS, type NoiseReason, type RecordingEffect } from "@/lib/recordingStepsApi";
import type { TeachStep } from "@/components/recording/stepEditorModel";
import { defineMessages, t } from "@/lib/i18n";
import { enumLabel, enumTitle } from "@/lib/enumLabel";

const MSG = defineMessages({
  sensitive: { id: "teach.step-teach-cells.sensitive", defaultMessage: "Nhạy cảm", description: "Huy hiệu bước chứa dữ liệu nhạy cảm" },
  noise: { id: "teach.step-teach-cells.noise", defaultMessage: "Có vẻ là nhiễu: {reason}", description: "Huy hiệu gợi ý bước nhiễu; {reason} = lý do" },
  submitPoint: { id: "teach.step-teach-cells.submit-point", defaultMessage: "Điểm gửi", description: "Huy hiệu bước gửi dữ liệu lên server" },
  param: { id: "teach.step-teach-cells.param", defaultMessage: "Tham số: {label}", description: "Huy hiệu tham số gắn vào bước; {label} = nhãn tham số" },
  stepN: { id: "teach.step-teach-cells.step-n", defaultMessage: "Bước {n}", description: "Mô tả dự phòng của bước; {n} bắt đầu từ 1" },
  effect: { id: "teach.step-teach-cells.effect", defaultMessage: "Loại", description: "Nhãn ô chọn loại thao tác (đọc/ghi)" },
  effectAria: { id: "teach.step-teach-cells.effect-aria", defaultMessage: "Loại thao tác của bước {n}", description: "aria-label ô chọn loại thao tác; {n} = số bước" },
  read: { id: "teach.step-teach-cells.read", defaultMessage: "Chỉ đọc", description: "Loại thao tác: chỉ đọc" },
  write: { id: "teach.step-teach-cells.write", defaultMessage: "Ghi / gửi", description: "Loại thao tác: ghi / gửi" },
  unmarkSubmitAria: { id: "teach.step-teach-cells.unmark-submit-aria", defaultMessage: "Bỏ đánh dấu bước {n} là bước gửi", description: "aria-label nút bỏ đánh dấu bước gửi; {n} = số bước" },
  markSubmitAria: { id: "teach.step-teach-cells.mark-submit-aria", defaultMessage: "Đánh dấu bước {n} là bước gửi", description: "aria-label nút đánh dấu bước gửi; {n} = số bước" },
  unmarkSubmit: { id: "teach.step-teach-cells.unmark-submit", defaultMessage: "Bỏ bước gửi", description: "Nút bỏ đánh dấu bước gửi" },
  markSubmit: { id: "teach.step-teach-cells.mark-submit", defaultMessage: "Là bước gửi", description: "Nút đánh dấu bước gửi" },
  markParamAria: { id: "teach.step-teach-cells.mark-param-aria", defaultMessage: "Đánh dấu giá trị bước {n} là tham số", description: "aria-label nút đánh dấu tham số; {n} = số bước" },
  markParam: { id: "teach.step-teach-cells.mark-param", defaultMessage: "Là tham số", description: "Nút đánh dấu giá trị bước là tham số" },
});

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
  const shown = step.action === "navigate" || step.action === "goto" ? step.url
    : step.action === SCREENSHOT_ACTION && typeof step.name === "string" ? `${step.name}.png` : step.value;
  return (
    <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:gap-3">
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge className="bg-line-soft text-muted">{stepActionLabel(step.action)}</Badge>
          {step.sensitive && <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.sensitive)}</Badge>}
          {reason && <Badge wrap className="bg-status-warn-bg text-status-warn" title={enumTitle(reason)}>{t(MSG.noise, { reason: enumLabel(NOISE_REASON_LABELS, reason, "NOISE_REASON_LABELS") })}</Badge>}
          {isSubmit && <Badge className="bg-status-err-bg text-status-err">{t(MSG.submitPoint)}</Badge>}
          {paramLabel && <Badge className="bg-status-info-bg text-status-info">{t(MSG.param, { label: paramLabel })}</Badge>}
        </div>
        <span className="truncate text-xs text-ink">{step.description_auto || t(MSG.stepN, { n: index + 1 })}</span>
        {shown && !step.sensitive && <span className="truncate font-mono text-[11px] text-muted">{shown}</span>}
      </div>

      <label className="flex items-center gap-1.5 text-xs text-muted">
        <span>{t(MSG.effect)}</span>
        <select
          className={SELECT_CLS}
          value={step.effect ?? "write"}
          disabled={readOnly}
          aria-label={t(MSG.effectAria, { n: index + 1 })}
          onChange={(e) => onEffectChange(step._id, e.target.value as RecordingEffect)}
        >
          <option value="read">{t(MSG.read)}</option>
          <option value="write">{t(MSG.write)}</option>
        </select>
      </label>

      <button
        type="button"
        className={LINK_BTN_CLS}
        disabled={readOnly}
        aria-pressed={!!step.submits}
        aria-label={t(step.submits ? MSG.unmarkSubmitAria : MSG.markSubmitAria, { n: index + 1 })}
        onClick={() => onToggleSubmit(step._id)}
      >
        {t(step.submits ? MSG.unmarkSubmit : MSG.markSubmit)}
      </button>

      {onMarkParam && (
        <button
          type="button"
          className={LINK_BTN_CLS}
          disabled={readOnly || !!paramLabel || !canBeParam(step)}
          aria-label={t(MSG.markParamAria, { n: index + 1 })}
          onClick={() => onMarkParam(step)}
        >
          {t(MSG.markParam)}
        </button>
      )}
    </div>
  );
}
