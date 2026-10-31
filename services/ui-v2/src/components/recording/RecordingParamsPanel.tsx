/**
 * Bảng tham số có kiểu + kỳ vọng chạy thử của một bản ghi (spec D-5 / D-6) —
 * presentational; `RecordingEditor` giữ dữ liệu và gọi API.
 * Lỗi hiện đúng dòng: lỗi phía form (`schemaIssues`, theo vị trí) và lỗi server
 * (`422 param_invalid{key, reason}`, theo khoá).
 */
import { Button, ErrorNote } from "@/components/ui";
import type { RecordingExpectations, RecordingParam } from "@/lib/recordingStepsApi";
import { ParamSchemaRow, type StepOption } from "@/components/recording/ParamSchemaRow";
import { ExpectationsEditor } from "@/components/recording/ExpectationsEditor";
import { removeParam, updateParam } from "@/components/recording/paramSchemaModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.recording-params-panel.title", defaultMessage: "Tham số có kiểu", description: "Tiêu đề phần tham số có kiểu của thao tác đã dạy" },
  hint: { id: "teach.recording-params-panel.hint", defaultMessage: "Bấm “Là tham số” ở một bước để đổi giá trị đã ghi thành tham số. Form chạy, lịch và thẻ chat đều đọc cùng bảng này.", description: "Hướng dẫn cách tạo tham số từ một bước" },
  empty: { id: "teach.recording-params-panel.empty", defaultMessage: "Chưa có tham số — bản ghi chạy đúng các giá trị đã ghi.", description: "Trạng thái rỗng khi chưa có tham số" },
  saved: { id: "teach.recording-params-panel.saved", defaultMessage: "Đã lưu tham số.", description: "Thông báo đã lưu tham số" },
  saving: { id: "teach.recording-params-panel.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang lưu" },
  save: { id: "teach.recording-params-panel.save", defaultMessage: "Lưu tham số", description: "Nút lưu tham số" },
  reset: { id: "teach.recording-params-panel.reset", defaultMessage: "Hoàn tác", description: "Nút hoàn tác thay đổi tham số chưa lưu" },
});

export interface RecordingParamsPanelProps {
  params: RecordingParam[];
  expectations: RecordingExpectations | null;
  onParamsChange: (next: RecordingParam[]) => void;
  onExpectationsChange: (next: RecordingExpectations) => void;
  stepOptions: StepOption[];
  /** Lỗi theo dòng (vị trí trong `params`). */
  errorsByIndex: Map<number, string[]>;
  /** Lý do khoá cả bảng (vd danh sách bước chưa lưu); `null` = sửa được. */
  lockedReason: string | null;
  dirty: boolean;
  saving: boolean;
  saved: boolean;
  errorMessage: string | null;
  onSave: () => void;
  onReset: () => void;
  readOnly?: boolean;
}

export function RecordingParamsPanel({
  params, expectations, onParamsChange, onExpectationsChange, stepOptions, errorsByIndex, lockedReason,
  dirty, saving, saved, errorMessage, onSave, onReset, readOnly,
}: RecordingParamsPanelProps) {
  const locked = readOnly || lockedReason !== null;
  const hasIssues = [...errorsByIndex.values()].some((list) => list.length > 0);
  return (
    <section aria-labelledby="recording-params-title" className="flex flex-col gap-3">
      <div>
        <h3 id="recording-params-title" className="text-sm font-semibold text-ink">{t(MSG.title)}</h3>
        <p className="text-xs text-muted">
          {t(MSG.hint)}
        </p>
      </div>
      {lockedReason && <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-xs text-status-warn" role="status">{lockedReason}</p>}

      {params.length === 0 ? (
        <p className="text-xs text-muted">{t(MSG.empty)}</p>
      ) : (
        <ul role="list" className="divide-y divide-line-soft">
          {params.map((param, index) => (
            <ParamSchemaRow
              key={`${index}-${param.bind?.step_seq ?? "x"}`}
              param={param}
              index={index}
              stepOptions={stepOptions}
              errors={errorsByIndex.get(index) ?? []}
              onChange={(i, patch) => onParamsChange(updateParam(params, i, patch))}
              onRemove={(i) => onParamsChange(removeParam(params, i))}
              readOnly={locked}
            />
          ))}
        </ul>
      )}

      <ExpectationsEditor value={expectations} onChange={onExpectationsChange} readOnly={locked} />

      {errorMessage && <ErrorNote message={errorMessage} />}
      {saved && !dirty && <p className="text-xs text-status-ok" role="status">{t(MSG.saved)}</p>}
      <div className="flex flex-wrap gap-2">
        <Button disabled={locked || !dirty || saving || hasIssues} onClick={onSave}>
          {t(saving ? MSG.saving : MSG.save)}
        </Button>
        <Button variant="ghost" disabled={locked || !dirty || saving} onClick={onReset}>{t(MSG.reset)}</Button>
      </div>
    </section>
  );
}
