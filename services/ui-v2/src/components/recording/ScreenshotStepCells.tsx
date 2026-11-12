/**
 * Phần riêng của một bước "Chụp ảnh" trong `StepEditorTable` host `studio` (spec
 * recording-screenshot-evidence R-1 · R-8): tên ảnh, vùng chụp, dấu nhận biết (chỉ khi
 * chụp một vùng), vùng che, và lỗi ngay tại dòng. Chỉ hiển thị + phát sự kiện — biến
 * đổi và kiểm lỗi ở `stepEditorModel.ts`.
 */
import { Badge } from "@/components/ui";
import {
  SCREENSHOT_DEFAULT_SCOPE, SCREENSHOT_SCOPES, stepActionLabel, type ScreenshotFields, type ScreenshotScope,
} from "@/lib/recordingApi";
import { maskText, type EditableStep, type ScreenshotIssue } from "@/components/recording/stepEditorModel";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  name: { id: "teach.screenshot-step-cells.name", defaultMessage: "Tên ảnh", description: "Nhãn ô tên ảnh của bước chụp (thành tên tệp <tên>.png)" },
  nameAria: { id: "teach.screenshot-step-cells.name-aria", defaultMessage: "Tên ảnh của bước {n}", description: "aria-label ô tên ảnh; {n} = số bước" },
  scope: { id: "teach.screenshot-step-cells.scope", defaultMessage: "Chụp", description: "Nhãn ô chọn vùng chụp" },
  scopeAria: { id: "teach.screenshot-step-cells.scope-aria", defaultMessage: "Vùng chụp của bước {n}", description: "aria-label ô chọn vùng chụp; {n} = số bước" },
  scopeFullPage: { id: "teach.screenshot-step-cells.scope-full-page", defaultMessage: "Cả trang", description: "Vùng chụp: toàn bộ trang, kể cả phần phải cuộn" },
  scopeViewport: { id: "teach.screenshot-step-cells.scope-viewport", defaultMessage: "Phần đang hiện trên màn hình", description: "Vùng chụp: phần trang đang thấy trên màn hình" },
  scopeElement: { id: "teach.screenshot-step-cells.scope-element", defaultMessage: "Một vùng trên trang", description: "Vùng chụp: một phần tử trên trang (theo dấu nhận biết)" },
  selector: { id: "teach.screenshot-step-cells.selector", defaultMessage: "Dấu nhận biết vùng chụp", description: "Nhãn ô dấu nhận biết (selector) của vùng cần chụp" },
  selectorAria: { id: "teach.screenshot-step-cells.selector-aria", defaultMessage: "Dấu nhận biết vùng chụp của bước {n}", description: "aria-label ô dấu nhận biết vùng chụp; {n} = số bước" },
  mask: { id: "teach.screenshot-step-cells.mask", defaultMessage: "Vùng che (mỗi dòng một dấu nhận biết)", description: "Nhãn ô các vùng bị che bằng khối đặc trên ảnh" },
  maskAria: { id: "teach.screenshot-step-cells.mask-aria", defaultMessage: "Vùng che của bước {n}", description: "aria-label ô vùng che; {n} = số bước" },
  serverOnly: { id: "teach.screenshot-step-cells.server-only", defaultMessage: "Chỉ chạy trên trình duyệt của máy chủ, không chạy trên Cowork.", description: "Ghi chú: bước chụp ảnh không chạy được trên máy người dùng (Cowork)" },
  namePattern: { id: "teach.screenshot-step-cells.name-pattern", defaultMessage: "Tên ảnh chỉ gồm chữ thường không dấu, số và dấu gạch nối, bắt đầu bằng chữ, tối đa 63 ký tự.", description: "Lỗi: tên ảnh sai mẫu" },
  nameDuplicate: { id: "teach.screenshot-step-cells.name-duplicate", defaultMessage: "Tên ảnh này đã dùng cho một bước chụp khác.", description: "Lỗi: tên ảnh trùng trong cùng bản ghi" },
  selectorMissing: { id: "teach.screenshot-step-cells.selector-missing", defaultMessage: "Chụp một vùng cần dấu nhận biết của vùng đó.", description: "Lỗi: chọn chụp một vùng nhưng chưa có dấu nhận biết" },
});

const SCOPE_LABELS: Record<ScreenshotScope, MessageDescriptor> = {
  full_page: MSG.scopeFullPage,
  viewport: MSG.scopeViewport,
  element: MSG.scopeElement,
};

const ISSUE_LABELS: Record<ScreenshotIssue, MessageDescriptor> = {
  name_pattern: MSG.namePattern,
  name_duplicate: MSG.nameDuplicate,
  selector_missing: MSG.selectorMissing,
};

const CTRL =
  "w-full rounded-lg border border-line bg-card-2 px-2 py-1.5 text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60";

export interface ScreenshotStepCellsProps {
  step: EditableStep;
  index: number;
  issues: ScreenshotIssue[];
  onChange: (id: string, patch: ScreenshotFields) => void;
  onSelectorChange: (id: string, value: string) => void;
  onMaskChange: (id: string, text: string) => void;
  readOnly?: boolean;
}

export function ScreenshotStepCells({
  step, index, issues, onChange, onSelectorChange, onMaskChange, readOnly,
}: ScreenshotStepCellsProps) {
  const n = index + 1;
  const scope = step.scope ?? SCREENSHOT_DEFAULT_SCOPE;
  const errorId = `shot-${step._id}-errors`;
  const invalid = (issue: ScreenshotIssue) => issues.includes(issue) || undefined;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge className="bg-status-info-bg text-status-info">{stepActionLabel(step.action)}</Badge>
        <span className="text-[11px] text-muted">{t(MSG.serverOnly)}</span>
      </div>
      <div className="grid gap-2 lg:grid-cols-2">
        <label className="flex flex-col gap-1">
          <span className="text-[11px] uppercase tracking-wide text-muted">{t(MSG.name)}</span>
          <input
            className={`${CTRL} font-mono`}
            value={step.name ?? ""}
            disabled={readOnly}
            aria-label={t(MSG.nameAria, { n })}
            aria-invalid={invalid("name_pattern") ?? invalid("name_duplicate")}
            aria-describedby={issues.length > 0 ? errorId : undefined}
            onChange={(e) => onChange(step._id, { name: e.target.value })}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-[11px] uppercase tracking-wide text-muted">{t(MSG.scope)}</span>
          <select
            className={CTRL}
            value={scope}
            disabled={readOnly}
            aria-label={t(MSG.scopeAria, { n })}
            onChange={(e) => onChange(step._id, { scope: e.target.value as ScreenshotScope })}
          >
            {SCREENSHOT_SCOPES.map((s) => <option key={s} value={s}>{t(SCOPE_LABELS[s])}</option>)}
          </select>
        </label>
        {scope === "element" && (
          <label className="flex flex-col gap-1">
            <span className="text-[11px] uppercase tracking-wide text-muted">{t(MSG.selector)}</span>
            <input
              className={`${CTRL} font-mono`}
              value={step.selectors[0]?.value ?? ""}
              disabled={readOnly}
              aria-label={t(MSG.selectorAria, { n })}
              aria-invalid={invalid("selector_missing")}
              aria-describedby={issues.length > 0 ? errorId : undefined}
              onChange={(e) => onSelectorChange(step._id, e.target.value)}
            />
          </label>
        )}
        <label className="flex flex-col gap-1">
          <span className="text-[11px] uppercase tracking-wide text-muted">{t(MSG.mask)}</span>
          <textarea
            className={`${CTRL} font-mono`}
            rows={2}
            value={maskText(step)}
            disabled={readOnly}
            aria-label={t(MSG.maskAria, { n })}
            onChange={(e) => onMaskChange(step._id, e.target.value)}
          />
        </label>
      </div>
      {issues.length > 0 && (
        <ul id={errorId} className="text-xs text-status-err" role="alert">
          {issues.map((issue) => <li key={issue}>{t(ISSUE_LABELS[issue])}</li>)}
        </ul>
      )}
    </div>
  );
}
