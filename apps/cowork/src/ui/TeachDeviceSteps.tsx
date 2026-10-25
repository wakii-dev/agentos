/**
 * "Bước làm trên máy" of the open teach session: the steps that already have a
 * recording bound (`GET /devices/recordings/sessions/{id}`), reloaded when the
 * session stream says the draft or a recording changed.
 */
import { useEffect, useState } from "react";
import { Laptop } from "lucide-react";

import { Card, ErrorNote } from "@/components/ui";

import { type BoundRecording, readBoundRecordings } from "../deviceStep";
import { teachStepRecordings } from "../ipc";
import type { TeachLiveState } from "../teachLive";
import { TeachDeviceStep } from "./TeachDeviceStep";

export function TeachDeviceSteps({
  sessionId,
  reloadTick,
  testReplays,
}: {
  sessionId: string;
  reloadTick: number;
  testReplays: TeachLiveState["testReplays"];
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

  if (steps.length === 0 && !error) return null;
  return (
    <Card>
      <div className="flex items-center gap-2">
        <Laptop className="h-4 w-4 text-accent" aria-hidden="true" />
        <h3 className="text-sm font-semibold text-ink">Bước làm trên máy</h3>
      </div>
      {error && <div className="mt-2"><ErrorNote message={`Không tải được bước làm trên máy: ${error}`} /></div>}
      <ul className="mt-2 flex flex-col gap-2" data-testid="device-steps">
        {steps.map((step) => (
          <TeachDeviceStep key={step.stepKey} sessionId={sessionId} step={step} latest={testReplays[step.stepKey]} />
        ))}
      </ul>
    </Card>
  );
}
