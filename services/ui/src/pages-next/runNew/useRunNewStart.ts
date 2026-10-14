/**
 * RunNew run-start dispatch (MR !394 Package 2A.3 split).
 *
 * The guard order inside `onStartRun` is the verbatim pre-split order — untaught
 * recording → inverted date range → `run.trigger` telemetry span → generic / live /
 * offline dispatch — and the three payload shapes come from the pure builders in
 * ./runNewDerivations. On failure the canonical error is kept in state for the
 * persistent banner AND surfaced as a secondary toast; on success the error clears and
 * the page navigates to the new run.
 */
import { useCallback, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useIntl } from "react-intl";
import { useMutation } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { formatApiError } from "@/lib/api-errors";
import { emitSpan, tenantId } from "@/lib/telemetry";
import type { DateRangeViolation } from "@/lib/dateRange";
import { type WorkflowDef } from "./runNewTypes";
import { inputLabel } from "./runNewInputs";
import {
  buildGenericRunInputs,
  buildLiveRunPayload,
  normalizeColumnMap,
  type SessionStatusRow,
} from "./runNewDerivations";

export interface RunNewStartParams {
  id: string | undefined;
  wf: WorkflowDef | undefined;
  requiresSessions: boolean;
  liveMode: boolean;
  allSessionsReady: boolean;
  sessionStatus: SessionStatusRow[];
  values: Record<string, unknown>;
  uploads: Record<string, string | string[]>;
  fileInputs: WorkflowDef["inputs"];
  dateRangeViolations: DateRangeViolation[];
  hasPendingRecordings: boolean;
  teachFirstPending: () => void;
}

export function useRunNewStart({
  id,
  wf,
  requiresSessions,
  liveMode,
  allSessionsReady,
  sessionStatus,
  values,
  uploads,
  fileInputs,
  dateRangeViolations,
  hasPendingRecordings,
  teachFirstPending,
}: RunNewStartParams) {
  const navigate = useNavigate();
  const intl = useIntl();

  // Persistent canonical error banner for run start failures (SESSION_EXPIRED,
  // SESSION_REQUIRED, RUN_NOT_RUNNABLE, INVALID_DATE_RANGE, DEPENDENCY_UNAVAILABLE).
  const [runError, setRunError] = useState<unknown>(null);

  const startRunMutation = useMutation({
    mutationFn: (runInputs: Record<string, unknown>) =>
      api.startRun(id!, runInputs) as Promise<{ run_id: string }>,
    onSuccess: (data) => { setRunError(null); navigate(`/runs/${data.run_id}`); },
    // R-2 fail-loud: canonical errors (SESSION_EXPIRED, SESSION_REQUIRED,
    // RUN_NOT_RUNNABLE, INVALID_DATE_RANGE) carry structured detail + resolution.
    // Surface as a persistent ErrorMessage banner so the user sees what/where/fix.
    onError: (e: Error) => {
      setRunError(e);
      toast.error(formatApiError(e, intl, "runNew.error.startFailed"));
    },
  });

  const onStartRun = useCallback(() => {
    // Hard guard (defense-in-depth): an untaught browser-recording cannot replay, so
    // refuse to start even if the disabled Run button is bypassed (e.g. a programmatic
    // trigger). Hand the user to the teach flow instead of dispatching a doomed run.
    if (hasPendingRecordings) {
      toast.error(intl.formatMessage({ id: "runNew.v2.pendingRecording.blocked" }), {
        action: {
          label: intl.formatMessage({ id: "runNew.v2.pendingRecording.teachNow" }),
          onClick: teachFirstPending,
        },
      });
      return;
    }
    // Hard guard (defense-in-depth): an inverted date range would hang the replay at
    // export until timeout, so refuse to dispatch even if the disabled button is bypassed.
    if (dateRangeViolations.length > 0) {
      const v = dateRangeViolations[0];
      toast.error(intl.formatMessage(
        {
          id: "runNew.v2.invalidDateRange",
          defaultMessage: "Ngày bắt đầu ({from}) không được lớn hơn ngày kết thúc ({to}).",
        },
        { from: inputLabel(intl, v.fromKey), to: inputLabel(intl, v.toKey) },
      ));
      return;
    }
    emitSpan("run.trigger", {
      "workflow.id": id ?? "",
      "workflow.name": wf?.name ?? "",
      "run.mode": liveMode ? "live" : "upload",
      "tenant.id": tenantId(),
    });
    // GENERIC mode: workflow needs no external sessions → run with the plain
    // declared inputs, no session gate, no tax-specific payload.
    if (!requiresSessions) {
      // The run executes in the worker pod (a filesystem separate from the API pod
      // that served /uploads), so feed each upload input its MinIO object key — NOT
      // the API-pod local path held in `values`. The run-side upload bridge reads
      // the key back into a DataFrame before the ingest op runs.
      startRunMutation.mutate(buildGenericRunInputs(values, fileInputs, uploads));
      return;
    }
    if (liveMode) {
      if (!allSessionsReady) {
        toast.error(intl.formatMessage({ id: "runNew.error.sessionMissing" }));
        return;
      }
      // Build the per-portal payload from the sessions THIS workflow actually
      // declares. allSessionsReady already guarantees every active session has a
      // captured match, but a workflow may declare only a subset (e.g. bi only);
      // emit a key only for the source_systems present in activeRequiredSessions
      // so we never deref a missing session nor send a portal the flow won't use.
      startRunMutation.mutate(buildLiveRunPayload(values, sessionStatus));
    } else {
      startRunMutation.mutate({
        ...values,
        column_map: normalizeColumnMap(values.column_map),
        live_mode: false,
      });
    }
  }, [requiresSessions, liveMode, allSessionsReady, sessionStatus, values, startRunMutation, intl, id, wf, hasPendingRecordings, teachFirstPending, fileInputs, uploads, dateRangeViolations]);

  return {
    runError,
    onStartRun,
    startPending: startRunMutation.isPending,
    startRunVariables: startRunMutation.variables as Record<string, unknown> | undefined,
  };
}
