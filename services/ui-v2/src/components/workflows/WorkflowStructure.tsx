import type { ReactNode } from "react";
import { Card } from "@/components/ui";
import { inputTypeLabel } from "@/lib/labels";
import { hasOptionsSource } from "@/components/runs/runFormModel";
import type { StepBrief, WorkflowInput } from "@/lib/types";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  inputsTitle: { id: "work.workflows.structure.inputs-title", defaultMessage: "Dữ liệu cần cung cấp khi chạy", description: "Tiêu đề thẻ dữ liệu nhập khi chạy quy trình" },
  inputsDesc: { id: "work.workflows.structure.inputs-desc", defaultMessage: "Các thông tin này chỉ được nhập sau khi bạn chọn chạy quy trình.", description: "Mô tả thẻ dữ liệu nhập" },
  noInputs: { id: "work.workflows.structure.no-inputs", defaultMessage: "Quy trình không yêu cầu dữ liệu nhập thủ công.", description: "Khi quy trình không cần dữ liệu nhập" },
  required: { id: "work.workflows.structure.required", defaultMessage: " · Bắt buộc", description: "Hậu tố ô bắt buộc (giữ dấu cách + chấm giữa ở đầu)" },
  optional: { id: "work.workflows.structure.optional", defaultMessage: " · Không bắt buộc", description: "Hậu tố ô không bắt buộc (giữ dấu cách + chấm giữa ở đầu)" },
  stepsTitle: { id: "work.workflows.structure.steps-title", defaultMessage: "Cách quy trình hoạt động", description: "Tiêu đề thẻ các bước của quy trình" },
  noSteps: { id: "work.workflows.structure.no-steps", defaultMessage: "Chưa có mô tả bước.", description: "Khi chưa có bước nào" },
  stepFallback: { id: "work.workflows.structure.step-fallback", defaultMessage: "Bước {n}", description: "Tên bước khi không có tên; {n} = số thứ tự" },
});

/** `renderExtra` — nội dung thêm dưới một ô (vd mẫu cố định của ô tệp `stored`, R-11). */
export function WorkflowInputSummary({ inputs, renderExtra }: {
  inputs: WorkflowInput[]; renderExtra?: (input: WorkflowInput) => ReactNode;
}) {
  return (
    <Card className="mb-4">
      <h2 className="font-semibold text-ink">{t(MSG.inputsTitle)}</h2>
      <p className="mt-1 text-sm text-muted">{t(MSG.inputsDesc)}</p>
      {inputs.length === 0 ? (
        <p className="mt-4 rounded-xl bg-card-2 px-4 py-3 text-sm text-muted">{t(MSG.noInputs)}</p>
      ) : (
        <div className="mt-4 grid gap-2 sm:grid-cols-2">
          {inputs.map((input) => (
            <div key={input.name} className="rounded-xl border border-line bg-card-2/55 px-4 py-3">
              <div className="font-medium text-ink" data-i18n="user-content">{input.label || input.name}</div>
              <div className="mt-1 text-xs text-muted">{inputTypeLabel(input.type, { hasChoices: hasOptionsSource(input) })}{t(input.required ? MSG.required : MSG.optional)}</div>
              {renderExtra?.(input)}
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

export function WorkflowSteps({ steps }: { steps: StepBrief[] }) {
  return (
    <Card>
      <h2 className="mb-3 font-semibold text-ink">{t(MSG.stepsTitle)}</h2>
      {steps.length === 0 ? <p className="text-sm text-muted">{t(MSG.noSteps)}</p> : (
        <ol className="flex flex-col gap-2">
          {steps.map((step, index) => (
            <li key={step.id ?? index} className="flex gap-3 text-sm">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-line-soft text-xs font-semibold text-ink">{index + 1}</span>
              <div>
                <div className="font-medium text-ink" data-i18n="user-content">{step.name || t(MSG.stepFallback, { n: index + 1 })}</div>
                {step.description && <div className="text-muted" data-i18n="user-content">{step.description}</div>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
