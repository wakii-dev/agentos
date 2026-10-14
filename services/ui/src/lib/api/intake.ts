// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

import { call } from './_client';
import type { InferJoinResponse, IntakeBody, IntakeConfirmBody, IntakeConfirmResponse, IntakeDryRunResult, IntakeResponse, IntakeSpecRestore, SampleColumnsResponse, SlotData, SourceSample } from './intakeTypes';

export const intakeApi = {

  // ── Structured intake ("Cổng vào", spec teams-new-intake-mapping-layer) ──────
  // All three endpoints live behind the per-tenant `intake.structured` flag (404
  // when OFF). The FE only mounts the IntakePanel for tenants where the flag is on,
  // so these are never called for an unflagged tenant.
  //
  // POST /intake (Phase 5, R-02/R-04): extract the IntakeSchema from the requirement
  // doc/description (or the text already on the session when `doc` is omitted), map
  // each element onto a concrete primitive, and return the assessment + a live
  // readiness checklist. The mapper REFUSES unbuilt ops (they surface as `unmapped`),
  // and the readiness `issues` carry the MISSING_OP_PARAM strings the Phase-6 pickers
  // will resolve ("merge mode=join requires 'join_key'"). Shapes mirror
  // services/runtime/ai/intake_mapper.py (the canonical SoT).
  postIntake: async (sessionId: string, body: IntakeBody = {}): Promise<IntakeResponse> => {
    const res = await call<{ ok: boolean; data: IntakeResponse }>(
      `/v1/teams/${encodeURIComponent(sessionId)}/intake`,
      { method: 'POST', body: { doc: body.doc ?? '', locale: body.locale ?? 'vi' } },
    );
    return res.data;
  },
  // POST /intake/confirm (Phase 5, R-04): take the user-confirmed mapping, run the
  // DETERMINISTIC builder + the contract gate. A build refusal is a NORMAL outcome
  // (HTTP 200) → {built:false, issues:[vi strings]} which the panel renders back into
  // the readiness checklist (Phase 6 adds the pickers that resolve them); a clean
  // build → {built:true, definition, readiness} and the wizard advances.
  postIntakeConfirm: async (sessionId: string, body: IntakeConfirmBody = {}): Promise<IntakeConfirmResponse> => {
    const res = await call<{ ok: boolean; data: IntakeConfirmResponse }>(
      `/v1/teams/${encodeURIComponent(sessionId)}/intake/confirm`,
      { method: 'POST', body },
    );
    return res.data;
  },
  // GET /intake (R-09): the persisted IntakeSpec — re-entering intake restores the
  // last assessment + readiness (and, post-confirm, the locked choices + built
  // definition) instead of silently RE-extracting (which would reset overrides; the
  // spec's R-03 "a re-extract may fill blanks but never overwrite"). The IntakePanel
  // calls this first on mount and only falls back to POST /intake when nothing is
  // persisted; "Phân tích lại" is the explicit re-extract.
  getIntake: async (sessionId: string): Promise<IntakeSpecRestore> => {
    const res = await call<{ ok: boolean; data: IntakeSpecRestore }>(
      `/v1/teams/${encodeURIComponent(sessionId)}/intake`,
      { method: 'GET' },
    );
    return res.data ?? { intake: null };
  },
  putIntakeTestInput: async (
    sessionId: string, sourceName: string, value: string, purpose: 'source_sample' | 'trial' = 'trial',
  ): Promise<{ input_name: string; value: string; format: 'uri'; source_samples?: Record<string, SourceSample> }> => {
    const res = await call<{ ok: boolean; data: { input_name: string; value: string; format: 'uri' }; source_samples?: Record<string, SourceSample> }>(
      `/v1/teams/${encodeURIComponent(sessionId)}/intake/test-input`,
      { method: 'PUT', body: { source_name: sourceName, value, format: 'uri', purpose } },
    );
    return { ...res.data, source_samples: res.source_samples };
  },
  // Column-sampling (R-05): upload a CSV/XLSX SAMPLE file (multipart, mirroring
  // teamFromRequirement) so Phase-6 join_key/group_by pickers can offer REAL column
  // names. The backend (routes_intake.sample_columns) sanitizes the filename, runs
  // preview.detect_columns on a temp copy, and persists the detected columns on the
  // session under intake_spec.sample_columns keyed by `slotId` (stable per agent/op)
  // or fallback `inputName` (intake lane). Manages files as a list to prevent stale
  // column accumulation on re-upload.
  // `sheet` (spec excel-multi-sheet-selection R-1): read that sheet of a workbook sample.
  intakeSampleColumns: async (sessionId: string, file: File, slotId = '', inputName = '', sheet = ''): Promise<SampleColumnsResponse & { slot?: SlotData; source_samples?: Record<string, SourceSample> }> => {
    const fd = new FormData();
    fd.append('file', file);
    if (slotId) fd.append('slot_id', slotId);
    if (inputName) fd.append('input_name', inputName);
    if (sheet) fd.append('sheet', sheet);
    const res = await call<{ ok: boolean; data: SampleColumnsResponse; slot?: SlotData; source_samples?: Record<string, SourceSample> }>(
      `/v1/teams/${encodeURIComponent(sessionId)}/intake/sample-columns`,
      { method: 'POST', body: fd },
    );
    return { ...(res.data ?? { columns: [] }), slot: res.slot, source_samples: res.source_samples };
  },

  // Pick WHICH SHEET of an already-uploaded workbook the columns come from (spec
  // excel-multi-sheet-selection R-2), WITHOUT re-uploading the file: the upload response
  // already stored every sheet's header server-side, so the choice is resolved from the
  // session. Returns the merged slot (columns + sheet_used) so the caller applies it inline,
  // exactly like intakeSampleColumns — no extra GET /intake.
  // Several sheets of ONE workbook may feed the flow (a reference list + a data sheet): each
  // is sent as a repeated `sheets` field and becomes its own producer when the team is built.
  intakeChooseSampleSheet: async (
    sessionId: string, slotId: string, sheets: string[], filename = '',
  ): Promise<{ ok: boolean; slot?: SlotData; source_samples?: Record<string, SourceSample> }> => {
    const fd = new FormData();
    fd.append('slot_id', slotId);
    sheets.forEach((sheet) => fd.append('sheets', sheet));
    if (filename) fd.append('filename', filename);
    return call<{ ok: boolean; slot?: SlotData; source_samples?: Record<string, SourceSample> }>(
      `/v1/teams/${encodeURIComponent(sessionId)}/intake/sample-columns/sheet`,
      { method: 'POST', body: fd },
    );
  },
  // Delete one file or entire slot from sample_columns (DELETE /intake/sample-columns).
  // TD-0003: slot_id moved to query param (path-param causes 404 when slot contains `/`).
  // Omit `filename` to clear all files in the slot; provide filename to remove just that one.
  // TD-0004: returns `slot` (remaining slot data or null) so FE skips the extra GET /intake.
  deleteSampleFile: async (sessionId: string, slotId: string, filename = ''): Promise<{ ok: boolean; slot?: SlotData | null; source_samples?: Record<string, SourceSample> }> => {
    const params = new URLSearchParams({ slot_id: slotId });
    if (filename) params.set('filename', filename);
    return call<{ ok: boolean; slot?: SlotData | null; source_samples?: Record<string, SourceSample> }>(
      `/v1/teams/${encodeURIComponent(sessionId)}/intake/sample-columns?${params}`,
      { method: 'DELETE' },
    );
  },

  // Value-based join-key discovery resolves the two persisted source samples by identity.
  // File arguments remain accepted for the temporary legacy multipart lane.
  intakeInferJoin: async (
    sessionId: string, left: string | File, right: string | File,
  ): Promise<InferJoinResponse> => {
    const fd = new FormData();
    if (typeof left === 'string' && typeof right === 'string') {
      fd.append('left_source', left);
      fd.append('right_source', right);
    } else if (left instanceof File && right instanceof File) {
      fd.append('left', left);
      fd.append('right', right);
    } else {
      throw new TypeError('Join sample references must use the same mode');
    }
    const res = await call<{ ok: boolean; data: InferJoinResponse }>(
      `/v1/teams/${encodeURIComponent(sessionId)}/intake/infer-join`,
      { method: 'POST', body: fd },
    );
    return res.data ?? { candidates: [], pre_join_aggregate: null };
  },

  // Per-op dry-run (R-06): resolve persisted source samples and run the CONFIRMED
  // op-chain over them at intake — BEFORE teaching the
  // expensive browser fetch (logic ⟂ fetch). The backend
  // (routes_intake.intake_dry_run → _intake_dry_run.dry_run_for_session) sanitizes
  // each filename, runs the REAL interpreter on a BOUNDED sample (row/size/time cap
  // per OQ-3), and returns the chained per-op preview (table after EACH op) + an
  // honest per-agent verdict reconciled from that preview. A build that is not yet
  // ready (missing params / no intake) is NOT an HTTP error — it returns
  // {ok:false, issues:[…]} so the caller surfaces what to fill first. HTTP errors
  // (UNSUPPORTED_FORMAT / INVALID_FILENAME / FILE_TOO_LARGE(413) / TOO_MANY_FILES(413)
  // / SAMPLE_UNREADABLE(400) / NO_SAMPLE(400)) surface via the thrown ApiError.
  //
  // R-10 (golden-fixture verify): pass `opts.expected` (the known-good/expected
  // output CSV/XLSX) to ALSO diff the actual terminal frame against it. The backend
  // attaches `preview.golden` (a keyed-tolerant diff: match% + missing/extra/
  // value_differs buckets). `opts.goldenKeys` (comma-separated key columns; empty →
  // default join keys / first column) + `opts.goldenTolerance` (numeric amount
  // tolerance; empty → 0.01) tune the diff. Omit `expected` to skip the golden diff
  // entirely (the dry-run runs exactly as before — no `preview.golden`).
  intakeDryRun: async (
    sessionId: string,
    filesOrOpts: File[] | { expected?: File | null; goldenKeys?: string; goldenTolerance?: string } = {},
    legacyOpts: { expected?: File | null; goldenKeys?: string; goldenTolerance?: string } = {},
  ): Promise<IntakeDryRunResult> => {
    const files = Array.isArray(filesOrOpts) ? filesOrOpts : [];
    const opts = Array.isArray(filesOrOpts) ? legacyOpts : filesOrOpts;
    const fd = new FormData();
    for (const f of files) fd.append('files', f);
    if (opts.expected) fd.append('expected', opts.expected);
    if (opts.goldenKeys && opts.goldenKeys.trim()) fd.append('golden_keys', opts.goldenKeys.trim());
    if (opts.goldenTolerance && opts.goldenTolerance.trim()) fd.append('golden_tolerance', opts.goldenTolerance.trim());
    const res = await call<{ ok: boolean; data: IntakeDryRunResult }>(
      `/v1/teams/${encodeURIComponent(sessionId)}/intake/dry-run`,
      { method: 'POST', body: fd },
    );
    return res.data ?? { ok: false, issues: [] };
  },
};
