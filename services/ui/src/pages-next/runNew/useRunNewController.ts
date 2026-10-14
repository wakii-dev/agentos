/**
 * RunNew controller (MR !394 Package 2A.3 split).
 *
 * Owns the run form's own state (wizard step, values, uploads, column map, preview)
 * and composes the two adjacent hooks — session preflight and run-start dispatch — so
 * RunNew.tsx stays a composition root. Wizard step order/gating, the upload→key
 * substitution and every derived block are the verbatim pre-split ones.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { useIntl } from "react-intl";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import type { WizardStep } from "@/components/composite/Wizard";
import { api } from "@/lib/api";
import { formatApiError } from "@/lib/api-errors";
import { findDateRangeViolations } from "@/lib/dateRange";
import {
  HIDDEN_INPUTS,
  type PendingRecording,
  type PreviewData,
  type WorkflowDef,
} from "./runNewTypes";
import { isUploadInput } from "./runNewInputs";
import {
  buildInitialValues,
  cleanPrefillInputs,
  computeMissingRequiredInputs,
  computeMissingOfflineUploads,
  normalizePendingRecordings,
  normalizeColumnMap,
  normalizeWorkflow,
} from "./runNewDerivations";
import { useRunNewSessionGate } from "./useRunNewSessionGate";
import { useRunNewStart } from "./useRunNewStart";

export function useRunNewController() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const intl = useIntl();

  // Issue #8 Fix 5: when navigated from RunDetail's "rerun whole" button, the
  // prior run's inputs arrive via router state to prefill the wizard. The run is
  // re-confirmed through the same session gate/preflight (no one-click server
  // re-dispatch). Captured once (state may clear on re-render). Internal wiring
  // keys (``_session_agent_map``/``_run_chain``/``chain``) are NOT user inputs,
  // so they are stripped — the gate re-derives them server-side.
  const prefillInputs = useMemo<Record<string, unknown> | null>(() => {
    const raw = (location.state as { prefillInputs?: Record<string, unknown> } | null)?.prefillInputs;
    return cleanPrefillInputs(raw);
    // location.state is captured at mount; recomputing on every render is fine
    // (it returns a stable shape) but we intentionally key only on the state.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const [liveMode, setLiveMode] = useState(true);
  const [step, setStep] = useState(0);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [uploads, setUploads] = useState<Record<string, string | string[]>>({});
  const [preview, setPreview] = useState<PreviewData | null>(null);

  // ── Queries ──────────────────────────────────────────────────────────

  const workflowQuery = useQuery({
    queryKey: ["workflow", id],
    queryFn: () => api.workflow(id!) as Promise<WorkflowDef>,
    enabled: !!id,
  });

  const wfRaw = workflowQuery.data;
  // Normalize: inputs may be at top level or inside definition (API returns definition.inputs)
  const wf = useMemo(() => normalizeWorkflow(wfRaw), [wfRaw]);

  // ── Derived ──────────────────────────────────────────────────────────

  // GENERIC vs SESSION-GATED branch. The backend now derives `required_sessions`
  // from the workflow definition: tax-reconciliation → non-empty (cqt/bi/einvoice),
  // generic team workflows → []. Only when non-empty do we activate the
  // tax-reconciliation flow (session-readiness gate + file/mapping steps + the
  // cqt/bi/einvoice run payload). Empty → render just the declared inputs and run.
  const requiresSessions = (wf?.required_sessions?.length ?? 0) > 0;

  const { sessionStatus, allSessionsReady } = useRunNewSessionGate(requiresSessions, wf, liveMode);

  useEffect(() => {
    if (wf) {
      setValues(buildInitialValues(wf, prefillInputs));
    }
  }, [wf, prefillInputs]);

  const visibleInputs = useMemo(() => {
    if (!wf) return [];
    return wf.inputs.filter((i) => !HIDDEN_INPUTS.has(i.name) && !isUploadInput(i));
  }, [wf]);

  const fileInputs = useMemo(() => {
    if (!wf) return [];
    return wf.inputs.filter(isUploadInput);
  }, [wf]);

  // For a GENERIC workflow (no session gate) the run is blocked until every REQUIRED
  // declared input — including file uploads — is provided. This is what was missing:
  // an upload-source fetch agent declares a `file[]` input, but the form neither
  // rendered nor required it, so the run started without the file and failed. The
  // session-gated (tax) flow keeps its own readiness gate, so it is exempt here.
  const missingRequiredInputs = useMemo<string[]>(
    () => computeMissingRequiredInputs(wf, requiresSessions, values, uploads),
    [wf, requiresSessions, values, uploads],
  );

  // Inverted date-range guard (from > to). A recording replay injects these into the
  // portal picker via a programmatic fill that bypasses the widget's "to >= from"
  // constraint, so a bad range would hang the run at export until timeout. Detected
  // generically by field name; strict (from == to, a single-day range, is allowed).
  // The backend enforces the same rule (422 INVALID_DATE_RANGE) as the source of truth.
  const dateRangeViolations = useMemo(
    () => findDateRangeViolations(values),
    [values],
  );
  const missingOfflineUploads = useMemo<string[]>(
    () => computeMissingOfflineUploads(wf, requiresSessions, liveMode, uploads),
    [wf, requiresSessions, liveMode, uploads],
  );
  const columnMap = useMemo(() => normalizeColumnMap(values.column_map), [values.column_map]);

  // UNTAUGHT browser-recording agents (option a): a fetch agent bound to a recording
  // whose recording_id is still a ``rec_pending_*`` placeholder cannot replay, so the
  // run is blocked until the recording is taught in the recording studio. The BE
  // surfaces these as `pending_recordings`; we normalize defensively (drop rows with
  // no agent_id — there is no agent to teach — and, belt-and-braces, treat any row
  // whose recording_id is a `rec_pending` placeholder as untaught even if a future BE
  // ever lists taught recordings here). Empty when the BE omits the field → no gate.
  const pendingRecordings = useMemo<PendingRecording[]>(
    () => normalizePendingRecordings(wf),
    [wf],
  );

  const hasPendingRecordings = pendingRecordings.length > 0;

  // Hand the user straight to the recording studio for the FIRST untaught agent —
  // reuses the teach-gate CTA pattern from TeamCreation. ``?from=teams`` is omitted
  // here (the run form is not the team wizard); RecordingStudio's back nav falls back
  // to the agent page, which is correct from a run-form entry.
  const teachFirstPending = useCallback(() => {
    const first = pendingRecordings[0];
    if (!first) return;
    navigate(`/builder/agents/${encodeURIComponent(first.agentId)}/recording-studio`);
  }, [pendingRecordings, navigate]);

  const steps: WizardStep[] = useMemo(() => {
    // Generic mode (no required sessions) OR live mode: params → confirm. The
    // file-upload + column-mapping steps are tax-reconciliation-specific and only
    // appear for a session-requiring workflow running in offline (upload) mode.
    if (!requiresSessions || liveMode) {
      return [
        { id: "params", label: intl.formatMessage({ id: "runNew.step.params" }) },
        { id: "confirm", label: intl.formatMessage({ id: "runNew.step.confirm" }) },
      ];
    }
    return [
      { id: "params", label: intl.formatMessage({ id: "runNew.step.params" }) },
      { id: "files", label: intl.formatMessage({ id: "runNew.step.files" }) },
      { id: "mapping", label: intl.formatMessage({ id: "runNew.step.mapping" }) },
      { id: "confirm", label: intl.formatMessage({ id: "runNew.step.confirm" }) },
    ];
  }, [requiresSessions, liveMode, intl]);

  // ── Handlers ─────────────────────────────────────────────────────────

  const updateValue = useCallback((name: string, v: unknown) => setValues((s) => ({ ...s, [name]: v })), []);
  const matchColumn = useCallback((sourceId: string, targetId: string) => {
    setValues((currentValues) => {
      const currentMap = normalizeColumnMap(currentValues.column_map);
      return { ...currentValues, column_map: { ...currentMap, cqt: { ...currentMap.cqt, [targetId]: sourceId } } };
    });
  }, []);

  const handleUpload = useCallback(async (name: string, files: File[]) => {
    const paths: string[] = [];
    const keys: string[] = [];
    for (const f of files) {
      const r = (await api.upload(f)) as { path: string; key?: string | null };
      paths.push(r.path);
      // Prefer the MinIO object key (worker-pod readable); fall back to the local
      // path only when object storage is not configured (dev without S3).
      keys.push(r.key ?? r.path);
    }
    const pathVal = files.length === 1 ? paths[0] : paths;
    const keyVal = files.length === 1 ? keys[0] : keys;
    // `uploads` holds the run-facing object key(s); `values` keeps the local path
    // for the API-pod preview/mapping read (tax flow). The generic run substitutes
    // the key into the run inputs (see onStartRun) so the worker can read the file.
    setUploads((s) => ({ ...s, [name]: keyVal }));
    updateValue(name, pathVal);
  }, [updateValue]);

  const previewMutation = useMutation({
    mutationFn: () => api.previewUploads({
      cqt_files: values.cqt_files || [],
      bi_file: values.bi_file,
      column_map: columnMap,
      row_limit: 50,
    }) as Promise<PreviewData>,
    onSuccess: (data: PreviewData) => {
      setValues((currentValues) => {
        const currentMap = normalizeColumnMap(currentValues.column_map);
        return {
          ...currentValues,
          column_map: {
            cqt: { ...(data.suggested_mapping?.cqt || {}), ...currentMap.cqt },
            bi: { ...(data.suggested_mapping?.bi || {}), ...currentMap.bi },
          },
        };
      });
      setPreview(data);
    },
    // Error-contract migration (Stage 12): the pre-split page rendered the raw
    // exception text here. Relocating the mutation moved that baseline-registered
    // raw-render risk to a new path, and the Slice-0 inventory baseline is a frozen
    // historical snapshot that must not be regenerated — so the site is migrated to
    // the shared canonical formatter instead of carrying the raw message forward.
    onError: (e: Error) => toast.error(formatApiError(e, intl)),
  });

  // Live/upload toggle resets the wizard to step 0 — the same two state writes, in the
  // same order, the inline `onCheckedChange` handler performed before the split.
  const onLiveModeChange = useCallback((v: boolean) => { setLiveMode(v); setStep(0); }, []);

  // Kick the upload preview (column-mapping suggestion) — thin alias so the step
  // components never receive the whole mutation object.
  const startPreview = () => { previewMutation.mutate(); };

  const { runError, onStartRun, startPending, startRunVariables } = useRunNewStart({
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
  });

  return {
    id,
    workflowLoading: workflowQuery.isLoading,
    workflowError: workflowQuery.error,
    retryWorkflow: () => { void workflowQuery.refetch(); },
    wf,
    requiresSessions,
    liveMode,
    onLiveModeChange,
    step,
    setStep,
    steps,
    values,
    updateValue,
    uploads,
    handleUpload,
    visibleInputs,
    fileInputs,
    missingRequiredInputs,
    missingOfflineUploads,
    dateRangeViolations,
    pendingRecordings,
    hasPendingRecordings,
    teachFirstPending,
    sessionStatus,
    allSessionsReady,
    preview,
    previewPending: previewMutation.isPending,
    startPreview,
    matchColumn,
    runError,
    startPending,
    startRunVariables,
    onStartRun,
  };
}
