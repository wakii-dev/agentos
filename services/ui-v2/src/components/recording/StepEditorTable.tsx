/**
 * Bảng các bước đã ghi — MỘT editor, hai host (spec teach-recorded-workflow-e2e R-3,
 * ADR `adr-recording-step-list-not-opchain-surface`): `studio` (màn Sửa các bước của thư
 * viện bản ghi) và `teach` (thẻ bước máy của Dạy việc). Đây là dữ liệu bản ghi, KHÔNG
 * phải op-chain (`operations[]`) — không đọc, không ghi op nào.
 *
 * Chỉ hiển thị + phát sự kiện; mọi biến đổi nằm ở `stepEditorModel.ts` (hàm thuần, có
 * test). Đổi thứ tự bằng nút Lên/Xuống (bàn phím dùng được, không thêm dep kéo-thả).
 */
import { ArrowDown, ArrowUp, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui";
import { stepActionLabel } from "@/lib/recordingApi";
import {
  DATE_PARAMS, LOGIN_BOUNDARY_ACTION, dateParamOf, type DateParam, type EditableStep, type StepRow, type TeachStep,
} from "@/components/recording/stepEditorModel";
import { StepTeachCells, type StepTeachCellsProps } from "@/components/recording/StepTeachCells";

const INPUT_CLS =
  "w-full rounded-lg border border-line bg-card-2 px-2 py-1.5 font-mono text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const SELECT_CLS =
  "rounded-lg border border-line bg-card-2 px-2 py-1.5 text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
export const ICON_BTN_CLS =
  "grid h-7 w-7 place-items-center rounded-lg border border-line text-muted transition hover:text-ink disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

const DATE_PARAM_LABELS: Record<DateParam, string> = {
  date_from: "Từ ngày",
  date_to: "Đến ngày",
};

interface CommonProps<T extends StepRow> {
  steps: T[];
  onMove: (index: number, delta: -1 | 1) => void;
  onRemove: (id: string) => void;
  readOnly?: boolean;
}

export interface StudioStepEditorProps extends CommonProps<EditableStep> {
  host?: "studio";
  onSelectorChange: (id: string, value: string) => void;
  onValueChange: (id: string, value: string) => void;
  onDateBind: (id: string, param: DateParam | "") => void;
}

export interface TeachStepEditorProps extends CommonProps<TeachStep>, Omit<StepTeachCellsProps, "step" | "index"> {
  host: "teach";
}

export type StepEditorTableProps = StudioStepEditorProps | TeachStepEditorProps;

function MoveButtons({ index, count, label, onMove, onRemove, readOnly }: {
  index: number; count: number; label: string; onMove: (index: number, delta: -1 | 1) => void;
  onRemove?: () => void; readOnly?: boolean;
}) {
  return (
    <div className="flex gap-1">
      <button type="button" className={ICON_BTN_CLS} aria-label={`Đưa ${label} lên trên`} disabled={readOnly || index === 0} onClick={() => onMove(index, -1)}>
        <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      <button type="button" className={ICON_BTN_CLS} aria-label={`Đưa ${label} xuống dưới`} disabled={readOnly || index === count - 1} onClick={() => onMove(index, 1)}>
        <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      {onRemove && (
        <button type="button" className={ICON_BTN_CLS} aria-label={`Xóa ${label}`} disabled={readOnly} onClick={onRemove}>
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

export function StepEditorTable(props: StepEditorTableProps) {
  const { steps, onMove, onRemove, readOnly } = props;
  if (steps.length === 0) {
    return <p className="text-sm text-muted">Bản ghi chưa có bước nào.</p>;
  }

  return (
    <ul role="list" className="divide-y divide-line-soft">
      {steps.map((step, index) => {
        if (step.action === LOGIN_BOUNDARY_ACTION) {
          return (
            <li key={step._id} className="flex items-center gap-3 py-3">
              <span className="flex-1 border-t border-dashed border-accent/60" aria-hidden="true" />
              <Badge className="bg-status-info-bg text-status-info">Hết pha đăng nhập</Badge>
              <span className="flex-1 border-t border-dashed border-accent/60" aria-hidden="true" />
              <MoveButtons index={index} count={steps.length} label="mốc đăng nhập" onMove={onMove} readOnly={readOnly} />
            </li>
          );
        }

        if (props.host === "teach") {
          return (
            <li key={step._id} className="grid gap-2 py-3 lg:grid-cols-[2.5rem_1fr_auto] lg:items-center">
              <span className="font-mono text-xs text-muted">{index + 1}</span>
              <StepTeachCells {...props} step={step as TeachStep} index={index} />
              <MoveButtons index={index} count={steps.length} label={`bước ${index + 1}`} onMove={onMove}
                onRemove={() => onRemove(step._id)} readOnly={readOnly} />
            </li>
          );
        }

        const studio = step as EditableStep;
        const selector = studio.selectors[0]?.value ?? "";
        const bound = dateParamOf(studio);
        return (
          <li key={step._id} className="grid gap-2 py-3 lg:grid-cols-[2.5rem_8rem_1fr_1fr_9rem_5rem] lg:items-center">
            <span className="font-mono text-xs text-muted">{index + 1}</span>

            <div className="flex flex-wrap items-center gap-1.5">
              <Badge className="bg-line-soft text-muted">{stepActionLabel(studio.action)}</Badge>
              {studio.sensitive && <Badge className="bg-status-warn-bg text-status-warn">Nhạy cảm</Badge>}
            </div>

            <label className="flex flex-col gap-1">
              <span className="text-[11px] uppercase tracking-wide text-muted">
                Dấu nhận biết<span className="sr-only"> của bước {index + 1}</span>
              </span>
              <input
                className={INPUT_CLS}
                value={selector}
                aria-label={`Dấu nhận biết của bước ${index + 1}`}
                onChange={(e) => props.onSelectorChange(step._id, e.target.value)}
              />
            </label>

            <label className="flex flex-col gap-1">
              <span className="text-[11px] uppercase tracking-wide text-muted">
                Giá trị<span className="sr-only"> của bước {index + 1}</span>
              </span>
              <input
                className={INPUT_CLS}
                value={studio.value ?? ""}
                disabled={bound !== ""}
                aria-label={`Giá trị của bước ${index + 1}`}
                onChange={(e) => props.onValueChange(step._id, e.target.value)}
              />
              <span className="text-[11px] text-muted">{studio.description_auto}</span>
            </label>

            <label className="flex flex-col gap-1">
              <span className="text-[11px] uppercase tracking-wide text-muted">Ngày</span>
              <select
                className={SELECT_CLS}
                value={bound}
                aria-label={`Gán ngày cho bước ${index + 1}`}
                onChange={(e) => props.onDateBind(step._id, e.target.value as DateParam | "")}
              >
                <option value="">Ngày cố định</option>
                {DATE_PARAMS.map((p) => (
                  <option key={p} value={p}>{DATE_PARAM_LABELS[p]}</option>
                ))}
              </select>
            </label>

            <MoveButtons index={index} count={steps.length} label={`bước ${index + 1}`} onMove={onMove}
              onRemove={() => onRemove(step._id)} readOnly={readOnly} />
          </li>
        );
      })}
    </ul>
  );
}
