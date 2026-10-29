import { Card } from "@/components/ui";
import { inputTypeLabel } from "@/lib/labels";
import { hasOptionsSource } from "@/components/runs/runFormModel";
import type { StepBrief, WorkflowInput } from "@/lib/types";

export function WorkflowInputSummary({ inputs }: { inputs: WorkflowInput[] }) {
  return (
    <Card className="mb-4">
      <h2 className="font-semibold text-ink">Dữ liệu cần cung cấp khi chạy</h2>
      <p className="mt-1 text-sm text-muted">Các thông tin này chỉ được nhập sau khi bạn chọn chạy quy trình.</p>
      {inputs.length === 0 ? (
        <p className="mt-4 rounded-xl bg-card-2 px-4 py-3 text-sm text-muted">Quy trình không yêu cầu dữ liệu nhập thủ công.</p>
      ) : (
        <div className="mt-4 grid gap-2 sm:grid-cols-2">
          {inputs.map((input) => (
            <div key={input.name} className="rounded-xl border border-line bg-card-2/55 px-4 py-3">
              <div className="font-medium text-ink">{input.label || input.name}</div>
              <div className="mt-1 text-xs text-muted">{inputTypeLabel(input.type, { hasChoices: hasOptionsSource(input) })}{input.required ? " · Bắt buộc" : " · Không bắt buộc"}</div>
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
      <h2 className="mb-3 font-semibold text-ink">Cách quy trình hoạt động</h2>
      {steps.length === 0 ? <p className="text-sm text-muted">Chưa có mô tả bước.</p> : (
        <ol className="flex flex-col gap-2">
          {steps.map((step, index) => (
            <li key={step.id ?? index} className="flex gap-3 text-sm">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-line-soft text-xs font-semibold text-ink">{index + 1}</span>
              <div>
                <div className="font-medium text-ink">{step.name || `Bước ${index + 1}`}</div>
                {step.description && <div className="text-muted">{step.description}</div>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
