/**
 * One machine step of the open teach session (spec teach-recorded-workflow-e2e
 * R-6, D-3 "Màn Cowork"): the recording bound to it, its steps READ-ONLY
 * ("Xem bước" — editing is the Portal's one step editor, ADR
 * recording-step-list-not-opchain-surface), and "Chạy thử" on this machine.
 *
 * The test replay's verdict arrives on the session stream (`test_replay.done`,
 * folded by `teachLiveReducer`); this card then reads the full result once.
 */
import { useEffect, useState } from "react";
import { ListOrdered, PlayCircle } from "lucide-react";

import { Badge, Button, ErrorNote } from "@/components/ui";

import {
  type BoundRecording,
  type StepList,
  type TestReplay,
  noiseLabel,
  readStepList,
  readTestReplay,
} from "../deviceStep";
import { recordingStepsGet, testReplayGet, testReplayStart } from "../ipc";
import type { TestReplayVerdict } from "../teachLive";
import { TestReplayResult } from "./TestReplayResult";

export function TeachDeviceStep({
  sessionId,
  step,
  latest,
}: {
  sessionId: string;
  step: BoundRecording;
  /** The latest verdict the session stream reported for this step. */
  latest: { readonly id: string; readonly verdict: TestReplayVerdict } | undefined;
}) {
  const [list, setList] = useState<StepList | null>(null);
  const [open, setOpen] = useState(false);
  const [replay, setReplay] = useState<TestReplay | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const toggleSteps = () => {
    setOpen((v) => !v);
    if (list || open) return;
    void recordingStepsGet(step.recordingId)
      .then((payload) => setList(readStepList(payload)))
      .catch((e: unknown) => setError(String(e)));
  };

  const runTest = () => {
    setBusy(true);
    setError("");
    void testReplayStart({ teach_session_id: sessionId, step_key: step.stepKey, recording_id: step.recordingId })
      .then((payload) => setReplay(readTestReplay(payload)))
      .catch((e: unknown) => setError(String(e)))
      .finally(() => setBusy(false));
  };

  // The stream said this step's test finished (here or from the Portal): read it.
  const doneId = latest && latest.verdict !== "pending" ? latest.id : null;
  useEffect(() => {
    if (!doneId) return;
    let live = true;
    void testReplayGet(doneId)
      .then((payload) => live && setReplay(readTestReplay(payload)))
      .catch((e: unknown) => live && setError(String(e)));
    return () => {
      live = false;
    };
  }, [doneId]);

  return (
    <li className="rounded-xl border border-line bg-card p-3" data-testid={`device-step-${step.stepKey}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-medium text-ink">{step.name}</span>
        <Badge className={step.effect === "read" ? "bg-card-2 text-muted" : "bg-status-warn-bg text-status-warn"}>
          {step.effect === "read" ? "Chỉ đọc" : "Có ghi"}
        </Badge>
      </div>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button variant="ghost" className="px-3 py-1 text-xs" aria-expanded={open}
          data-testid={`device-step-steps-${step.stepKey}`} onClick={toggleSteps}>
          <ListOrdered className="h-3.5 w-3.5" aria-hidden="true" />Xem bước ({step.stepCount})
        </Button>
        <Button className="px-3 py-1 text-xs" disabled={busy}
          data-testid={`device-step-test-${step.stepKey}`} onClick={runTest}>
          <PlayCircle className="h-3.5 w-3.5" aria-hidden="true" />Chạy thử
        </Button>
      </div>
      {open && list && (
        <ol className="mt-2 flex flex-col gap-1 text-xs" data-testid={`device-step-list-${step.stepKey}`}>
          {list.rows.map((row) => (
            <li key={row.seq} data-seq={row.seq} className="flex flex-wrap items-center gap-1.5 text-ink">
              <span className="text-muted">{row.seq + 1}.</span>
              <span>{row.description || row.action}</span>
              {row.value && <span className="text-muted">· {row.value}</span>}
              <span className="text-muted">· {row.effect === "read" ? "đọc" : "ghi"}</span>
              {row.isSubmit && <Badge className="bg-status-warn-bg text-status-warn">điểm gửi</Badge>}
              {row.endsLogin && <Badge className="bg-card-2 text-muted">hết đăng nhập</Badge>}
              {row.hint && <span className="text-status-warn">⚠ {noiseLabel(row.hint)}</span>}
            </li>
          ))}
        </ol>
      )}
      {replay && <TestReplayResult replay={replay} />}
      {error && <div className="mt-2"><ErrorNote message={error} /></div>}
    </li>
  );
}
