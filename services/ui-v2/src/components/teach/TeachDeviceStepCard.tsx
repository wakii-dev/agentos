/**
 * Một bước "làm trên máy" (spec `tax-reconciliation-onboarding` R-3 · R-4; mở rộng ở
 * `teach-recorded-workflow-e2e` R-3 · R-4 · R-5 · R-6 · R-7 · R-10).
 *
 * Thứ tự trong thẻ là thứ tự người dạy cần (TD-0931): bản ghi → "Loại thao tác" (đọc/ghi)
 * → danh sách bước đã ghi (editor DUY NHẤT `RecordingEditor`, host `teach` — không phải
 * op-chain, ADR `adr-recording-step-list-not-opchain-surface`) → danh sách tham số nếu bước
 * chạy lặp → "Chạy thử bước này" → ghi lại / tham số cố định / dùng lại bản ghi.
 *
 * Trình bày: dữ liệu bền nằm trong `teachReducer` (rules §3.4) và tới qua props; hành động
 * đi qua `useTeachDeviceSteps`. Query duy nhất ở đây là schema tham số của bản ghi (đọc,
 * chung khoá cache với editor) để dựng cột bảng lặp + giá trị mẫu cho lần chạy thử.
 */
import { useQuery } from "@tanstack/react-query";
import { Laptop, Video } from "lucide-react";
import { Badge, Button, Spinner } from "@/components/ui";
import { coworkRecordLink, type RecordingEffect } from "@/lib/deviceStepApi";
import { recordingStepsApi, type RecordingStepListSaved } from "@/lib/recordingStepsApi";
import { iterateParams, type ParamScalar } from "@/lib/teachParamSetApi";
import { TeachDeviceEffectField } from "@/components/teach/TeachDeviceEffectField";
import { TeachDeviceFixedParams, TeachDeviceReuse } from "@/components/teach/TeachDeviceFixedParams";
import { TeachDeviceRecordBox } from "@/components/teach/TeachDeviceRecordBox";
import { TeachRecordingDisclosure } from "@/components/teach/TeachRecordingDisclosure";
import { TeachDeviceTestPanel } from "@/components/teach/TeachDeviceTestPanel";
import { TeachParamSetTable } from "@/components/teach/TeachParamSetTable";
import {
  effectiveEffect, effectiveParams, type DeviceStepView, type ReusableRecording,
} from "@/components/teach/teachDeviceModel";
import type { TeachDeviceTestRef } from "@/components/teach/teachDeviceReducer";
import { EMPTY_PARAM_SET, typedValues, type TeachParamSetDraft } from "@/components/teach/teachParamSetModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  unnamed: { id: "teach.device-step-card.unnamed", defaultMessage: "Bước chưa đặt tên", description: "Tên thay thế khi bước máy chưa có tên" },
  inMap: { id: "teach.device-step-card.in-map", defaultMessage: "Chạy lặp theo danh sách", description: "Nhãn: bước chạy lặp theo danh sách tham số" },
  recorded: { id: "teach.device-step-card.recorded", defaultMessage: "Đã ghi: {count, plural, other {# bước}}", description: "Nhãn số bước đã ghi của bản ghi; {count} = số bước" },
  notRecorded: { id: "teach.device-step-card.not-recorded", defaultMessage: "Chưa ghi", description: "Nhãn: bước chưa có bản ghi" },
  reused: { id: "teach.device-step-card.reused", defaultMessage: "Dùng lại bản ghi “{name}”.", description: "Ghi chú bước đang dùng lại bản ghi khác; {name} = tên bản ghi" },
  needRow: { id: "teach.device-step-card.need-row", defaultMessage: "Thêm ít nhất một dòng vào danh sách để chạy thử với giá trị của dòng đó.", description: "Gợi ý: bước lặp cần ít nhất một dòng để chạy thử" },
  reRecord: { id: "teach.device-step-card.re-record", defaultMessage: "Ghi lại trên Cowork", description: "Nút ghi lại bước trên Cowork" },
  record: { id: "teach.device-step-card.record", defaultMessage: "Ghi trên Cowork", description: "Nút ghi bước trên Cowork" },
  saving: { id: "teach.device-step-card.saving", defaultMessage: "Đang lưu…", description: "Spinner khi đang lưu bước" },
});

export interface TeachDeviceStepCardProps {
  index: number;
  step: DeviceStepView;
  sessionId: string;
  reusable: ReusableRecording[];
  recordOpen: boolean;
  busy: boolean;
  edits: Record<string, string> | undefined;
  onOpenRecord: () => void;
  onCloseRecord: () => void;
  onAttach: (recordingId: string) => void;
  onEditParam: (name: string, value: string) => void;
  onDiscardParams: () => void;
  onSaveParams: (params: Record<string, string>) => void;
  /** Đang lưu loại thao tác của bản ghi đang gắn (TD-0674). */
  effectSaving: boolean;
  effectError: string | null;
  onSetEffect: (effect: RecordingEffect) => void;
  /** Lần chạy thử mới nhất của bước (con trỏ trong reducer) + trạng thái gửi. */
  testRef?: TeachDeviceTestRef;
  testing?: boolean;
  testError?: string | null;
  onRunTest?: (sample: Record<string, ParamScalar>) => void;
  /** Danh sách tham số của bước lặp (bản nháp trong `state.form.paramSets`). */
  paramSet?: TeachParamSetDraft;
  onParamSetChange?: (next: TeachParamSetDraft) => void;
  /** Danh sách bước vừa lưu thành phiên bản mới. */
  onRecordingSaved?: (saved: RecordingStepListSaved) => void;
}

export function TeachDeviceStepCard(props: TeachDeviceStepCardProps) {
  const { index, step, sessionId, reusable, recordOpen, busy, edits } = props;
  const params = effectiveParams(step, edits);
  const dirty = edits !== undefined && Object.keys(edits).length > 0;
  const idBase = `device-step-${index}`;
  const recordingId = step.recording?.recording_id ?? null;
  const link = coworkRecordLink({
    teach_session_id: sessionId, step_key: step.stepKey, start_url: step.targetUrl, label: step.name,
  });
  const paramsQuery = useQuery({
    queryKey: ["recording-params", recordingId],
    queryFn: () => recordingStepsApi.getParams(recordingId as string),
    enabled: recordingId !== null && step.mapStepId !== null,
  });
  const iterate = iterateParams(paramsQuery.data);
  const paramSet = props.paramSet ?? EMPTY_PARAM_SET;
  // Bước lặp: chạy thử với dòng ĐẦU TIÊN của danh sách (D-9: ≥ 1 dòng; còn lại kiểm ở lượt thật).
  const firstRow = paramSet.rows[0];
  const sample = step.mapStepId && firstRow ? typedValues(firstRow, iterate) : {};

  return (
    <li className="rounded-xl border border-line bg-card-2 px-3 py-3" data-testid="device-step">
      <div className="flex items-center gap-2">
        <Laptop className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
        <h3 className="min-w-0 truncate text-sm font-medium text-ink" data-i18n="user-content">{step.name || t(MSG.unnamed)}</h3>
        {step.mapStepId && <Badge className="shrink-0 bg-status-info-bg text-status-info">{t(MSG.inMap)}</Badge>}
        <Badge className={`ml-auto shrink-0 ${step.recording ? "bg-status-ok-bg text-status-ok" : "bg-status-warn-bg text-status-warn"}`}>
          {step.recording ? t(MSG.recorded, { count: step.recording.step_count }) : t(MSG.notRecorded)}
        </Badge>
      </div>
      {step.recording && !step.recording.recorded_here && (
        <p className="mt-1 text-xs text-muted">{t(MSG.reused, { name: step.recording.name || step.recording.recording_id })}</p>
      )}
      {step.recording && (
        <TeachDeviceEffectField
          idBase={idBase}
          recording={step.recording}
          proposed={step.proposedEffect}
          saving={props.effectSaving}
          error={props.effectError}
          onChange={props.onSetEffect}
        />
      )}
      {recordingId && <TeachRecordingDisclosure recordingId={recordingId} onSaved={props.onRecordingSaved} />}
      {step.mapStepId && props.onParamSetChange && (
        <TeachParamSetTable idBase={idBase} params={iterate} value={paramSet} onChange={props.onParamSetChange} />
      )}
      {props.onRunTest && (
        <TeachDeviceTestPanel
          testRef={props.testRef}
          testing={props.testing ?? false}
          error={props.testError ?? null}
          effect={effectiveEffect(step.recording)}
          canTest={recordingId !== null && (!step.mapStepId || firstRow !== undefined)}
          inMap={step.mapStepId !== null}
          onRun={() => props.onRunTest?.(sample)}
        />
      )}
      {step.mapStepId && recordingId && !firstRow && (
        <p className="mt-1 text-xs text-muted">{t(MSG.needRow)}</p>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button variant="ghost" onClick={recordOpen ? props.onCloseRecord : props.onOpenRecord} aria-expanded={recordOpen}>
          <Video className="h-4 w-4" aria-hidden="true" /> {t(step.recording ? MSG.reRecord : MSG.record)}
        </Button>
        {busy && <Spinner label={t(MSG.saving)} />}
      </div>
      {recordOpen && <TeachDeviceRecordBox idBase={idBase} link={link} submitsForm={step.submitsForm} />}

      <TeachDeviceFixedParams
        idBase={idBase}
        params={params}
        dirty={dirty}
        busy={busy}
        onEditParam={props.onEditParam}
        onSaveParams={props.onSaveParams}
        onDiscardParams={props.onDiscardParams}
      />
      <TeachDeviceReuse idBase={idBase} reusable={reusable} busy={busy} onAttach={props.onAttach} />
    </li>
  );
}
