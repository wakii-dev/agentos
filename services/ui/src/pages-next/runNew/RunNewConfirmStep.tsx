/**
 * RunNew confirm step (MR !394 Package 2A.3 split).
 *
 * Markup moved verbatim from the pre-split RunNew.tsx owner: the review summary, the
 * missing-required-input and inverted-date-range notices, the untaught-recording block
 * reason, and the Run button whose disabled predicate is unchanged (pending start, or
 * any of the three blocking gates).
 */
import { useIntl } from "react-intl";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { DateRangeViolation } from "@/lib/dateRange";
import { inputLabel } from "./runNewInputs";
import type { RunInputDef, WorkflowDef } from "./runNewTypes";

export function RunNewConfirmStep({
  wf,
  requiresSessions,
  liveMode,
  visibleInputs,
  fileInputs,
  values,
  uploads,
  missingRequiredInputs,
  dateRangeViolations,
  hasPendingRecordings,
  teachFirstPending,
  confirmStepIdx,
  setStep,
  onStartRun,
  startPending,
}: {
  wf: WorkflowDef;
  requiresSessions: boolean;
  liveMode: boolean;
  visibleInputs: RunInputDef[];
  fileInputs: RunInputDef[];
  values: Record<string, unknown>;
  uploads: Record<string, string | string[]>;
  missingRequiredInputs: string[];
  dateRangeViolations: DateRangeViolation[];
  hasPendingRecordings: boolean;
  teachFirstPending: () => void;
  confirmStepIdx: number;
  setStep: (step: number) => void;
  onStartRun: () => void;
  startPending: boolean;
}) {
  const intl = useIntl();
  return (
    <Card>
      <CardHeader><CardTitle>{intl.formatMessage({ id: "runNew.step.confirm" })}</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        <div className="rounded-md border p-4 text-sm space-y-2">
          <p><span className="text-muted-foreground">{intl.formatMessage({ id: "runNew.confirm.workflow" })}:</span> {wf.name}</p>
          {requiresSessions && (
            <p>
              <span className="text-muted-foreground">{intl.formatMessage({ id: "runNew.confirm.mode" })}:</span>{" "}
              {liveMode
                ? intl.formatMessage({ id: "runNew.confirm.modeLive" })
                : intl.formatMessage({ id: "runNew.confirm.modeUpload" })}
            </p>
          )}
          {visibleInputs.map((inp) => (
            <p key={inp.name}>
              <span className="text-muted-foreground">
                {inputLabel(intl, inp.name)}:
              </span>{" "}
              {String(values[inp.name] ?? "—")}
            </p>
          ))}
          {!requiresSessions && fileInputs.map((inp) => {
            const u = uploads[inp.name];
            const count = Array.isArray(u) ? u.length : u ? 1 : 0;
            return (
              <p key={inp.name}>
                <span className="text-muted-foreground">
                  {inputLabel(intl, inp.name)}:
                </span>{" "}
                {count > 0
                  ? intl.formatMessage({ id: "runNew.v2.uploaded" }, { count })
                  : "—"}
              </p>
            );
          })}
        </div>
        {missingRequiredInputs.length > 0 && (
          <p className="text-xs text-destructive">
            {intl.formatMessage({
              id: "runNew.v2.missingRequired",
              defaultMessage: "Vui lòng cung cấp đủ tham số bắt buộc (gồm tệp tải lên) trước khi chạy.",
            })}
          </p>
        )}
        {dateRangeViolations.length > 0 && (
          <p className="text-xs text-destructive" role="alert" data-testid="run-date-range-error">
            {intl.formatMessage(
              {
                id: "runNew.v2.invalidDateRange",
                defaultMessage: "Ngày bắt đầu ({from}) không được lớn hơn ngày kết thúc ({to}).",
              },
              {
                from: inputLabel(intl, dateRangeViolations[0].fromKey),
                to: inputLabel(intl, dateRangeViolations[0].toKey),
              },
            )}
          </p>
        )}
        {/*
         * Untaught browser-recording → Run is blocked (option a): repeat the
         * block reason here next to the disabled Run button + a teach CTA.
         */}
        {hasPendingRecordings && (
          <div className="flex items-center justify-between gap-3">
            <p className="text-xs text-status-warn">
              {intl.formatMessage({ id: "runNew.v2.pendingRecording.blocked" })}
            </p>
            <Button size="sm" variant="outline" className="shrink-0" onClick={teachFirstPending}>
              {intl.formatMessage({ id: "runNew.v2.pendingRecording.teachNow" })}
            </Button>
          </div>
        )}
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => setStep(confirmStepIdx - 1)}>
            {intl.formatMessage({ id: "runNew.action.back" })}
          </Button>
          <Button
            onClick={onStartRun}
            disabled={startPending || missingRequiredInputs.length > 0 || dateRangeViolations.length > 0 || hasPendingRecordings}
          >
            {startPending
              ? intl.formatMessage({ id: "runNew.action.starting" })
              : intl.formatMessage({ id: "runNew.action.start" })}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
