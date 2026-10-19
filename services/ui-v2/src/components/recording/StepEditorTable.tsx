/**
 * Bảng sửa các bước đã ghi — chỉ hiển thị + phát sự kiện; mọi biến đổi nằm ở
 * `stepEditorModel.ts` (hàm thuần, có test).
 *
 * v2 kéo-thả bằng `dnd-kit`; ui-v2 không có thư viện đó và spec không cho thêm dep
 * (rules §13.1.6) nên đổi thứ tự bằng nút Lên/Xuống — bàn phím dùng được ngay, không
 * cần sensor riêng.
 */
import { ArrowDown, ArrowUp, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui";
import { stepActionLabel } from "@/lib/recordingApi";
import {
  DATE_PARAMS, LOGIN_BOUNDARY_ACTION, dateParamOf, type DateParam, type EditableStep,
} from "@/components/recording/stepEditorModel";

const INPUT_CLS =
  "w-full rounded-lg border border-line bg-card-2 px-2 py-1.5 font-mono text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const SELECT_CLS =
  "rounded-lg border border-line bg-card-2 px-2 py-1.5 text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const ICON_BTN_CLS =
  "grid h-7 w-7 place-items-center rounded-lg border border-line text-muted transition hover:text-ink disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

const DATE_PARAM_LABELS: Record<DateParam, string> = {
  date_from: "Từ ngày",
  date_to: "Đến ngày",
};

export interface StepEditorTableProps {
  steps: EditableStep[];
  onMove: (index: number, delta: -1 | 1) => void;
  onRemove: (id: string) => void;
  onSelectorChange: (id: string, value: string) => void;
  onValueChange: (id: string, value: string) => void;
  onDateBind: (id: string, param: DateParam | "") => void;
}

export function StepEditorTable({
  steps, onMove, onRemove, onSelectorChange, onValueChange, onDateBind,
}: StepEditorTableProps) {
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
              <div className="flex gap-1">
                <button type="button" className={ICON_BTN_CLS} aria-label="Đưa mốc đăng nhập lên trên" disabled={index === 0} onClick={() => onMove(index, -1)}>
                  <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
                <button type="button" className={ICON_BTN_CLS} aria-label="Đưa mốc đăng nhập xuống dưới" disabled={index === steps.length - 1} onClick={() => onMove(index, 1)}>
                  <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </div>
            </li>
          );
        }

        const selector = step.selectors[0]?.value ?? "";
        const bound = dateParamOf(step);
        return (
          <li key={step._id} className="grid gap-2 py-3 lg:grid-cols-[2.5rem_8rem_1fr_1fr_9rem_5rem] lg:items-center">
            <span className="font-mono text-xs text-muted">{index + 1}</span>

            <div className="flex flex-wrap items-center gap-1.5">
              <Badge className="bg-line-soft text-muted">{stepActionLabel(step.action)}</Badge>
              {step.sensitive && <Badge className="bg-status-warn-bg text-status-warn">Nhạy cảm</Badge>}
            </div>

            <label className="flex flex-col gap-1">
              <span className="text-[11px] uppercase tracking-wide text-muted">
                Dấu nhận biết<span className="sr-only"> của bước {index + 1}</span>
              </span>
              <input
                className={INPUT_CLS}
                value={selector}
                aria-label={`Dấu nhận biết của bước ${index + 1}`}
                onChange={(e) => onSelectorChange(step._id, e.target.value)}
              />
            </label>

            <label className="flex flex-col gap-1">
              <span className="text-[11px] uppercase tracking-wide text-muted">
                Giá trị<span className="sr-only"> của bước {index + 1}</span>
              </span>
              <input
                className={INPUT_CLS}
                value={step.value ?? ""}
                disabled={bound !== ""}
                aria-label={`Giá trị của bước ${index + 1}`}
                onChange={(e) => onValueChange(step._id, e.target.value)}
              />
              <span className="text-[11px] text-muted">{step.description_auto}</span>
            </label>

            <label className="flex flex-col gap-1">
              <span className="text-[11px] uppercase tracking-wide text-muted">Ngày</span>
              <select
                className={SELECT_CLS}
                value={bound}
                aria-label={`Gán ngày cho bước ${index + 1}`}
                onChange={(e) => onDateBind(step._id, e.target.value as DateParam | "")}
              >
                <option value="">Ngày cố định</option>
                {DATE_PARAMS.map((p) => (
                  <option key={p} value={p}>{DATE_PARAM_LABELS[p]}</option>
                ))}
              </select>
            </label>

            <div className="flex gap-1">
              <button type="button" className={ICON_BTN_CLS} aria-label={`Đưa bước ${index + 1} lên trên`} disabled={index === 0} onClick={() => onMove(index, -1)}>
                <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
              <button type="button" className={ICON_BTN_CLS} aria-label={`Đưa bước ${index + 1} xuống dưới`} disabled={index === steps.length - 1} onClick={() => onMove(index, 1)}>
                <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
              <button type="button" className={ICON_BTN_CLS} aria-label={`Xóa bước ${index + 1}`} onClick={() => onRemove(step._id)}>
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
