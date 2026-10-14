/**
 * RunNew pure derivations (MR !394 Package 2A.3 split).
 *
 * Each function body below is the verbatim body of the matching `useMemo` /
 * `useEffect` / `onStartRun` block in the pre-split RunNew.tsx owner. Only the
 * signature (and, where noted, the single line that read a query object instead of an
 * argument) changed, so the derived gating and the run-start payload shapes are the
 * same values the page produced before the split.
 */
import { HIDDEN_INPUTS, type ColumnMap, type PendingRecording, type RequiredSession, type SessionRow, type WorkflowDef } from "./runNewTypes";
import { isUploadInput } from "./runNewInputs";

/** Rerun-whole prefill from router state: internal wiring keys are stripped. */
export function cleanPrefillInputs(
  raw: Record<string, unknown> | undefined,
): Record<string, unknown> | null {
  if (!raw || typeof raw !== "object") return null;
  const cleaned: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(raw)) {
    if (k.startsWith("_") || k === "chain") continue;
    cleaned[k] = v;
  }
  return cleaned;
}

/** Normalize: inputs may be at top level or inside definition (API returns definition.inputs) */
export function normalizeWorkflow(wfRaw: WorkflowDef | undefined): WorkflowDef | undefined {
  if (!wfRaw) return undefined;
  const raw = wfRaw as unknown as Record<string, unknown>;
  const def = raw.definition as Record<string, unknown> | undefined;
  const inputs = (raw.inputs ?? def?.inputs ?? []) as WorkflowDef["inputs"];
  const required_sessions = (raw.required_sessions ?? def?.required_sessions ?? []) as WorkflowDef["required_sessions"];
  // The BE (other lane) surfaces untaught browser-recordings as a top-level field.
  // Read top-level first, fall back to definition, default to [] so the FE degrades
  // gracefully (no banner, no gate) when the BE has not yet shipped the field.
  const pending_recordings = (raw.pending_recordings ?? def?.pending_recordings ?? []) as WorkflowDef["pending_recordings"];
  return { ...wfRaw, inputs, required_sessions, pending_recordings } as WorkflowDef;
}

/** Schema defaults, then rerun-whole prefill for declared inputs (prefill wins). */
export function buildInitialValues(
  wf: WorkflowDef,
  prefillInputs: Record<string, unknown> | null,
): Record<string, unknown> {
  const defaults: Record<string, unknown> = {};
  wf.inputs.forEach((inp) => { if (inp.default !== undefined) defaults[inp.name] = inp.default; });
  // Prefill (rerun-whole) takes precedence over the schema default for any
  // input the workflow declares; unknown prior keys are ignored.
  if (prefillInputs) {
    wf.inputs.forEach((inp) => {
      if (inp.name in prefillInputs) defaults[inp.name] = prefillInputs[inp.name];
    });
  }
  return defaults;
}

/** Canonical column-map shape for form state and every request payload. */
export function normalizeColumnMap(value: unknown): ColumnMap {
  const map = value && typeof value === "object" ? value as Partial<ColumnMap> : {};
  return {
    cqt: map.cqt && typeof map.cqt === "object" ? { ...map.cqt } : {},
    bi: map.bi && typeof map.bi === "object" ? { ...map.bi } : {},
  };
}

/** Declared `required_sessions` × the /portal-catalog entity set (DB SoT). */
export function buildActiveRequiredSessions(
  requiresSessions: boolean,
  wf: WorkflowDef | undefined,
  catalogData: Array<{ source_system: string; entities?: string[] }> | undefined,
): RequiredSession[] {
  if (!requiresSessions) return [];
  const catalog = catalogData ?? [];
  const entityMap = new Map(catalog.map((c) => [c.source_system, c.entities ?? []]));
  const out: RequiredSession[] = [];
  for (const decl of wf?.required_sessions ?? []) {
    const ss = decl.source_system;
    const entities = entityMap.get(ss) ?? [];
    if (entities.length > 0) {
      for (const e of entities) out.push({ source_system: ss, entity: e, label: `sessions.entity.${e}` });
    } else {
      out.push({ source_system: ss, entity: null, label: `sessions.system.${ss}` });
    }
  }
  return out;
}

/** Required declared inputs (uploads included) still missing — generic flow only. */
export function computeMissingRequiredInputs(
  wf: WorkflowDef | undefined,
  requiresSessions: boolean,
  values: Record<string, unknown>,
  uploads: Record<string, string | string[]>,
): string[] {
  if (!wf || requiresSessions) return [];
  return wf.inputs
    .filter((i) => i.required && !HIDDEN_INPUTS.has(i.name))
    .filter((i) => {
      if (isUploadInput(i)) {
        const u = uploads[i.name];
        return !u || (Array.isArray(u) && u.length === 0);
      }
      const v = values[i.name];
      return v === undefined || v === null || v === "";
    })
    .map((i) => i.name);
}

/** Required upload fields still missing from the session-gated offline step. */
export function computeMissingOfflineUploads(
  wf: WorkflowDef | undefined,
  requiresSessions: boolean,
  liveMode: boolean,
  uploads: Record<string, string | string[]>,
): string[] {
  if (!wf || !requiresSessions || liveMode) return [];
  return wf.inputs
    .filter((input) => input.required && isUploadInput(input))
    .filter((input) => {
      const upload = uploads[input.name];
      return !upload || (Array.isArray(upload) && upload.length === 0);
    })
    .map((input) => input.name);
}

/** Untaught browser-recording rows the run form gates on. */
export function normalizePendingRecordings(wf: WorkflowDef | undefined): PendingRecording[] {
  const rows = wf?.pending_recordings ?? [];
  const out: PendingRecording[] = [];
  for (const r of rows) {
    const agentId = (r?.agent_id ?? "").toString().trim();
    if (!agentId) continue;
    const recordingId = r?.recording_id ? r.recording_id.toString() : null;
    // If a recording_id is present it MUST look untaught; a non-pending id here
    // would be a BE bug, so we don't gate on it (fail-open, never trap the user).
    if (recordingId && !recordingId.startsWith("rec_pending")) continue;
    out.push({ stepId: r?.step_id ? r.step_id.toString() : null, agentId, recordingId });
  }
  return out;
}

/** Per-prerequisite session readiness (captured + not expired). */
export function computeSessionStatus(
  sessionsData: SessionRow[] | undefined,
  activeRequiredSessions: RequiredSession[],
) {
  const sessions = sessionsData ?? [];
  return activeRequiredSessions.map((req) => {
    const match = sessions.find(
      (s) => s.source_system === req.source_system
        && (req.entity === null || s.entity === req.entity)
        && s.status === "captured"
        && (s.expires_in_days ?? Infinity) > 0
    );
    return { ...req, session: match, ready: !!match };
  });
}

/** One readiness row — inferred from the producer so the shape cannot drift. */
export type SessionStatusRow = ReturnType<typeof computeSessionStatus>[number];

/** GENERIC run inputs: substitute each upload's object key for the API-pod path. */
export function buildGenericRunInputs(
  values: Record<string, unknown>,
  fileInputs: WorkflowDef["inputs"],
  uploads: Record<string, string | string[]>,
): Record<string, unknown> {
  const runInputs: Record<string, unknown> = { ...values };
  for (const inp of fileInputs) {
    const key = uploads[inp.name];
    if (key != null) runInputs[inp.name] = key;
  }
  return runInputs;
}

/** Session-gated live payload: only the source_systems this workflow declares. */
export function buildLiveRunPayload(
  values: Record<string, unknown>,
  sessionStatus: SessionStatusRow[],
): Record<string, unknown> {
  const keyOf = (s: { session?: SessionRow }) => s.session?.session_id ?? s.session?.key;
  const cqtKeys = sessionStatus
    .filter((s) => s.source_system === "cqt_portal")
    .map(keyOf)
    .filter((k): k is string => !!k);
  const biStatus = sessionStatus.find((s) => s.source_system === "bi_report");
  const einvoiceStatus = sessionStatus.find((s) => s.source_system === "einvoice");

  const payload: Record<string, unknown> = {
    // Stage 3H/R-03: `chain` (tenant) is server-authoritative — derived from
    // the caller's Keycloak identity and overwritten server-side. The FE must
    // not send it (chain enum is a UI routing hint, NOT a security boundary).
    tu_ngay: values.tu_ngay,
    den_ngay: values.den_ngay,
    live_mode: true,
    date_range: { from: values.tu_ngay, to: values.den_ngay },
  };
  if (cqtKeys.length > 0) payload.cqt_session_keys = cqtKeys;
  if (biStatus) payload.bi_session_key = keyOf(biStatus);
  if (einvoiceStatus) payload.einvoice_session_key = keyOf(einvoiceStatus);
  return payload;
}
