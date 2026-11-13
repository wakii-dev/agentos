/**
 * Bảng các bước đã ghi — MỘT editor, hai host (spec teach-recorded-workflow-e2e R-3,
 * ADR `adr-recording-step-list-not-opchain-surface`): `studio` (màn Sửa các bước của thư
 * viện bản ghi) và `teach` (thẻ bước máy của Dạy việc). Đây là dữ liệu bản ghi, KHÔNG
 * phải op-chain (`operations[]`) — không đọc, không ghi op nào.
 *
 * Chỉ hiển thị + phát sự kiện; mọi biến đổi nằm ở `stepEditorModel.ts` (hàm thuần, có
 * test). Đổi thứ tự bằng nút Lên/Xuống (bàn phím dùng được, không thêm dep kéo-thả).
 */
import type { ReactNode } from "react";
import { ArrowDown, ArrowUp, ImagePlus, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui";
import { SCREENSHOT_ACTION, stepActionLabel, type ScreenshotFields } from "@/lib/recordingApi";
import {
  DATE_PARAMS, LOGIN_BOUNDARY_ACTION, dateParamOf, type DateParam, type EditableStep, type ScreenshotIssue, type StepRow,
  type TeachStep,
} from "@/components/recording/stepEditorModel";
import { StepTeachCells, type StepTeachCellsProps } from "@/components/recording/StepTeachCells";
import { ScreenshotStepCells } from "@/components/recording/ScreenshotStepCells";
import { defineMessages, t, tNode, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  dateFrom: { id: "teach.step-editor-table.date-from", defaultMessage: "Từ ngày", description: "Tham số ngày: từ ngày" },
  dateTo: { id: "teach.step-editor-table.date-to", defaultMessage: "Đến ngày", description: "Tham số ngày: đến ngày" },
  moveUp: { id: "teach.step-editor-table.move-up", defaultMessage: "Đưa {subject} lên trên", description: "aria-label nút đưa lên; {subject} = \"bước N\" hoặc \"mốc đăng nhập\"" },
  moveDown: { id: "teach.step-editor-table.move-down", defaultMessage: "Đưa {subject} xuống dưới", description: "aria-label nút đưa xuống; {subject} = \"bước N\" hoặc \"mốc đăng nhập\"" },
  remove: { id: "teach.step-editor-table.remove", defaultMessage: "Xóa {subject}", description: "aria-label nút xoá; {subject} = \"bước N\"" },
  insertShot: { id: "teach.step-editor-table.insert-screenshot", defaultMessage: "Chèn bước chụp ảnh sau {subject}", description: "aria-label + title nút chèn bước Chụp ảnh; {subject} = \"bước N\" hoặc \"mốc đăng nhập\"" },
  empty: { id: "teach.step-editor-table.empty", defaultMessage: "Bản ghi chưa có bước nào.", description: "Trạng thái rỗng của danh sách bước" },
  loginEnd: { id: "teach.step-editor-table.login-end", defaultMessage: "Hết pha đăng nhập", description: "Mốc ngăn cách: hết phần đăng nhập" },
  loginMarker: { id: "teach.step-editor-table.login-marker", defaultMessage: "mốc đăng nhập", description: "Chủ ngữ trong aria-label nút di chuyển mốc đăng nhập" },
  stepSubject: { id: "teach.step-editor-table.step-subject", defaultMessage: "bước {n}", description: "Chủ ngữ trong aria-label nút di chuyển/xoá bước; {n} = số bước" },
  sensitive: { id: "teach.step-editor-table.sensitive", defaultMessage: "Nhạy cảm", description: "Huy hiệu bước chứa dữ liệu nhạy cảm" },
  selector: { id: "teach.step-editor-table.selector", defaultMessage: "Dấu nhận biết<sr> của bước {n}</sr>", description: "Nhãn cột dấu nhận biết (selector); phần trong <sr> chỉ cho trình đọc màn hình" },
  selectorAria: { id: "teach.step-editor-table.selector-aria", defaultMessage: "Dấu nhận biết của bước {n}", description: "aria-label ô dấu nhận biết; {n} = số bước" },
  value: { id: "teach.step-editor-table.value", defaultMessage: "Giá trị<sr> của bước {n}</sr>", description: "Nhãn cột giá trị; phần trong <sr> chỉ cho trình đọc màn hình" },
  valueAria: { id: "teach.step-editor-table.value-aria", defaultMessage: "Giá trị của bước {n}", description: "aria-label ô giá trị; {n} = số bước" },
  date: { id: "teach.step-editor-table.date", defaultMessage: "Ngày", description: "Nhãn cột gán ngày" },
  dateAria: { id: "teach.step-editor-table.date-aria", defaultMessage: "Gán ngày cho bước {n}", description: "aria-label ô gán ngày; {n} = số bước" },
  fixedDate: { id: "teach.step-editor-table.fixed-date", defaultMessage: "Ngày cố định", description: "Lựa chọn ngày cố định (không gán tham số)" },
});

const INPUT_CLS =
  "w-full rounded-lg border border-line bg-card-2 px-2 py-1.5 font-mono text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const SELECT_CLS =
  "rounded-lg border border-line bg-card-2 px-2 py-1.5 text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
export const ICON_BTN_CLS =
  "grid h-7 w-7 place-items-center rounded-lg border border-line text-muted transition hover:text-ink disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

const DATE_PARAM_LABELS: Record<DateParam, MessageDescriptor> = {
  date_from: MSG.dateFrom,
  date_to: MSG.dateTo,
};

const SR = (chunks: ReactNode[]) => <span className="sr-only">{chunks}</span>;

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
  /** Bước "Chụp ảnh" (spec recording-screenshot-evidence R-8): chèn sau dòng `index`, sửa field, lỗi theo `_id`. */
  onInsertScreenshot: (index: number) => void;
  onScreenshotChange: (id: string, patch: ScreenshotFields) => void;
  onMaskChange: (id: string, text: string) => void;
  screenshotIssues: Map<string, ScreenshotIssue[]>;
}

export interface TeachStepEditorProps extends CommonProps<TeachStep>, Omit<StepTeachCellsProps, "step" | "index"> {
  host: "teach";
}

export type StepEditorTableProps = StudioStepEditorProps | TeachStepEditorProps;

function MoveButtons({ index, count, label, onMove, onRemove, onInsert, readOnly }: {
  index: number; count: number; label: string; onMove: (index: number, delta: -1 | 1) => void;
  onRemove?: () => void; onInsert?: () => void; readOnly?: boolean;
}) {
  return (
    <div className="flex gap-1">
      {onInsert && (
        <button type="button" className={ICON_BTN_CLS} aria-label={t(MSG.insertShot, { subject: label })}
          title={t(MSG.insertShot, { subject: label })} disabled={readOnly} onClick={onInsert}>
          <ImagePlus className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      )}
      <button type="button" className={ICON_BTN_CLS} aria-label={t(MSG.moveUp, { subject: label })} disabled={readOnly || index === 0} onClick={() => onMove(index, -1)}>
        <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      <button type="button" className={ICON_BTN_CLS} aria-label={t(MSG.moveDown, { subject: label })} disabled={readOnly || index === count - 1} onClick={() => onMove(index, 1)}>
        <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      {onRemove && (
        <button type="button" className={ICON_BTN_CLS} aria-label={t(MSG.remove, { subject: label })} disabled={readOnly} onClick={onRemove}>
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

export function StepEditorTable(props: StepEditorTableProps) {
  const { steps, onMove, onRemove, readOnly } = props;
  const insertAt = (index: number) => (props.host === "teach" ? undefined : () => props.onInsertScreenshot(index));
  if (steps.length === 0) {
    return <p className="text-sm text-muted">{t(MSG.empty)}</p>;
  }

  return (
    <ul role="list" className="divide-y divide-line-soft">
      {steps.map((step, index) => {
        if (step.action === LOGIN_BOUNDARY_ACTION) {
          return (
            <li key={step._id} className="flex items-center gap-3 py-3">
              <span className="flex-1 border-t border-dashed border-accent/60" aria-hidden="true" />
              <Badge className="bg-status-info-bg text-status-info">{t(MSG.loginEnd)}</Badge>
              <span className="flex-1 border-t border-dashed border-accent/60" aria-hidden="true" />
              <MoveButtons index={index} count={steps.length} label={t(MSG.loginMarker)} onMove={onMove}
                onInsert={insertAt(index)} readOnly={readOnly} />
            </li>
          );
        }

        if (props.host === "teach") {
          return (
            <li key={step._id} className="grid gap-2 py-3 lg:grid-cols-[2.5rem_1fr_auto] lg:items-center">
              <span className="font-mono text-xs text-muted">{index + 1}</span>
              <StepTeachCells {...props} step={step as TeachStep} index={index} />
              <MoveButtons index={index} count={steps.length} label={t(MSG.stepSubject, { n: index + 1 })} onMove={onMove}
                onRemove={() => onRemove(step._id)} readOnly={readOnly} />
            </li>
          );
        }

        const studio = step as EditableStep;
        const subject = t(MSG.stepSubject, { n: index + 1 });
        if (studio.action === SCREENSHOT_ACTION) {
          return (
            <li key={step._id} className="grid gap-2 py-3 lg:grid-cols-[2.5rem_1fr_auto] lg:items-start">
              <span className="font-mono text-xs text-muted">{index + 1}</span>
              <ScreenshotStepCells step={studio} index={index} issues={props.screenshotIssues.get(step._id) ?? []}
                onChange={props.onScreenshotChange} onSelectorChange={props.onSelectorChange}
                onMaskChange={props.onMaskChange} readOnly={readOnly} />
              <MoveButtons index={index} count={steps.length} label={subject} onMove={onMove}
                onRemove={() => onRemove(step._id)} onInsert={insertAt(index)} readOnly={readOnly} />
            </li>
          );
        }
        const selector = studio.selectors[0]?.value ?? "";
        const bound = dateParamOf(studio);
        return (
          <li key={step._id} className="grid gap-2 py-3 lg:grid-cols-[2.5rem_8rem_1fr_1fr_9rem_5rem] lg:items-center">
            <span className="font-mono text-xs text-muted">{index + 1}</span>

            <div className="flex flex-wrap items-center gap-1.5">
              <Badge className="bg-line-soft text-muted">{stepActionLabel(studio.action)}</Badge>
              {studio.sensitive && <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.sensitive)}</Badge>}
            </div>

            <label className="flex flex-col gap-1">
              <span className="text-[11px] uppercase tracking-wide text-muted">
                {tNode(MSG.selector, { n: index + 1, sr: SR })}
              </span>
              <input
                className={INPUT_CLS}
                value={selector}
                aria-label={t(MSG.selectorAria, { n: index + 1 })}
                onChange={(e) => props.onSelectorChange(step._id, e.target.value)}
              />
            </label>

            <label className="flex flex-col gap-1">
              <span className="text-[11px] uppercase tracking-wide text-muted">
                {tNode(MSG.value, { n: index + 1, sr: SR })}
              </span>
              <input
                className={INPUT_CLS}
                value={studio.value ?? ""}
                disabled={bound !== ""}
                aria-label={t(MSG.valueAria, { n: index + 1 })}
                onChange={(e) => props.onValueChange(step._id, e.target.value)}
              />
              <span className="text-[11px] text-muted">{studio.description_auto}</span>
            </label>

            <label className="flex flex-col gap-1">
              <span className="text-[11px] uppercase tracking-wide text-muted">{t(MSG.date)}</span>
              <select
                className={SELECT_CLS}
                value={bound}
                aria-label={t(MSG.dateAria, { n: index + 1 })}
                onChange={(e) => props.onDateBind(step._id, e.target.value as DateParam | "")}
              >
                <option value="">{t(MSG.fixedDate)}</option>
                {DATE_PARAMS.map((p) => (
                  <option key={p} value={p}>{t(DATE_PARAM_LABELS[p])}</option>
                ))}
              </select>
            </label>

            <MoveButtons index={index} count={steps.length} label={subject} onMove={onMove}
              onRemove={() => onRemove(step._id)} onInsert={insertAt(index)} readOnly={readOnly} />
          </li>
        );
      })}
    </ul>
  );
}
