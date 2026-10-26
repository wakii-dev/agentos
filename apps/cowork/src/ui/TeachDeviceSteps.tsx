/**
 * "Bước làm trên máy" of the open teach session:
 *  • các bước ĐÃ có recording bound (`GET /devices/recordings/sessions/{id}`),
 *    reloaded when the session stream says the draft or a recording changed;
 *  • các bước device CHƯA ghi (pending) — mỗi bước một nút "Ghi cho bước này"
 *    (spec cowork-teach-record-step R-2/R-3) mở luồng ghi của "Máy này".
 */
import { useEffect, useState } from "react";
import { Laptop, Video } from "lucide-react";

import { Badge, Button, Card, ErrorNote } from "@/components/ui";

import { type BoundRecording, readBoundRecordings } from "../deviceStep";
import { teachStepRecordings } from "../ipc";
import { pendingDeviceSteps, type TeachStepView } from "../teachDraftModel";
import type { RecordRequest } from "../recordRequest";
import type { TeachLiveState } from "../teachLive";
import { TeachDeviceStep } from "./TeachDeviceStep";

export function TeachDeviceSteps({
  sessionId,
  steps: draftSteps,
  reloadTick,
  testReplays,
  onRecordStep,
}: {
  sessionId: string;
  /** Bước của bản nháp (từ `teachDraftModel`) — để biết bước device nào chưa ghi. */
  steps: readonly TeachStepView[];
  reloadTick: number;
  testReplays: TeachLiveState["testReplays"];
  /** R-3: user bấm "Ghi cho bước này" → phát một RecordRequest cho bước đó. */
  onRecordStep: (request: RecordRequest) => void;
}) {
  const [steps, setSteps] = useState<BoundRecording[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    void teachStepRecordings(sessionId)
      .then((payload) => live && setSteps(readBoundRecordings(payload)))
      .catch((e: unknown) => live && setError(String(e)));
    return () => {
      live = false;
    };
  }, [sessionId, reloadTick]);

  const pending = pendingDeviceSteps(draftSteps, steps.map((s) => s.stepKey));

  if (steps.length === 0 && pending.length === 0 && !error) return null;
  return (
    <Card>
      <div className="flex items-center gap-2">
        <Laptop className="h-4 w-4 text-accent" aria-hidden="true" />
        <h3 className="text-sm font-semibold text-ink">Bước làm trên máy</h3>
      </div>
      {error && <div className="mt-2"><ErrorNote message={`Không tải được bước làm trên máy: ${error}`} /></div>}

      {pending.length > 0 && (
        <ul className="mt-2 flex flex-col gap-2" data-testid="device-steps-pending">
          {pending.map((step) => (
            <li
              key={step.stepKey}
              className="rounded-xl border border-line bg-card p-3"
              data-testid={`device-step-pending-${step.stepKey}`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-medium text-ink">{step.name || step.stepKey}</span>
                <Badge className="bg-status-warn-bg text-status-warn">Chưa ghi</Badge>
              </div>
              {step.mission && <p className="mt-1 text-xs text-muted">{step.mission}</p>}
              <div className="mt-2">
                <Button
                  className="px-3 py-1 text-xs"
                  data-testid={`device-step-record-${step.stepKey}`}
                  aria-label={`Ghi thao tác cho bước ${step.name || step.stepKey}`}
                  onClick={() =>
                    onRecordStep({
                      teach_session_id: sessionId,
                      step_key: step.stepKey,
                      start_url: step.targetUrl,
                      label: step.name || step.stepKey,
                    })
                  }
                >
                  <Video className="h-3.5 w-3.5" aria-hidden="true" />Ghi cho bước này
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {steps.length > 0 && (
        <ul className="mt-2 flex flex-col gap-2" data-testid="device-steps">
          {steps.map((step) => (
            <TeachDeviceStep key={step.stepKey} sessionId={sessionId} step={step} latest={testReplays[step.stepKey]} />
          ))}
        </ul>
      )}
    </Card>
  );
}
