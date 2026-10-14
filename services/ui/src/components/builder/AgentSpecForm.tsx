import { useState, useCallback, useEffect, useMemo } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Loader2, Save } from 'lucide-react';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { ApiError, extractSpecErrors, formatApiError, presentApiError } from '@/lib/api-errors';
import type { AgentSpec, SpecValidationError } from '@/types/agent-spec';
import { ErrorMessage } from '@/components/composite/ErrorMessage';
import { AgentOpChainContainer } from '@/components/builder/AgentOpChainContainer';
import { AgentSpecAdvanced } from '@/components/builder/AgentSpecAdvanced';
import { FetchSourceConfig, type FetchSourceSaved } from '@/pages-next/teamCreation/FetchSourceConfig';

interface AgentSpecFormProps {
  sessionId: string;
  agentId: string;
  /** Optional pre-loaded spec; when absent the form fetches via getAgentSpec. */
  initialSpec?: AgentSpec | null;
  onSaved?: (spec: AgentSpec, version: number) => void;
  /** Bump to force a re-fetch (e.g. after a chat re-proposal is approved). */
  refreshKey?: number;
  /** spec intake-column-provenance-picker R-3: columns from upstream agents with live
   *  step-ordinal labels. Passed to AgentOpChainContainer to show "sum_DueDebitAmount —
   *  bước 9 · từ An Khánh (aggregate)" in the picker dropdown. */
  upstreamColumns?: { column: string; sourceLabel: string }[];
}

/** Cheap structural live-validation (fail-closed mirror of the BE validator's
 *  shape checks). The authoritative validation is server-side on save — this
 *  only catches obvious blanks early so the Save button reflects intent. */
function liveValidate(spec: AgentSpec, intl: ReturnType<typeof useIntl>): SpecValidationError[] {
  const errs: SpecValidationError[] = [];
  const msg = (id: string) => intl.formatMessage({ id });
  if (!spec.name?.trim()) errs.push({ path: 'name', message: msg('agent_spec.validate.name_required') });
  if (!spec.mission?.trim()) errs.push({ path: 'mission', message: msg('agent_spec.validate.mission_required') });
  spec.inputs.forEach((inp, i) => {
    if (!inp.name?.trim()) errs.push({ path: `inputs[${i}].name`, message: msg('agent_spec.validate.input_name_required') });
    if (!inp.type?.trim()) errs.push({ path: `inputs[${i}].type`, message: msg('agent_spec.validate.input_type_required') });
  });
  spec.outputs.forEach((out, i) => {
    if (!out.name?.trim()) errs.push({ path: `outputs[${i}].name`, message: msg('agent_spec.validate.output_name_required') });
    if (!out.type?.trim()) errs.push({ path: `outputs[${i}].type`, message: msg('agent_spec.validate.output_type_required') });
  });
  spec.operations.forEach((op, i) => {
    if (!op.id?.trim()) errs.push({ path: `operations[${i}].id`, message: msg('agent_spec.validate.op_id_required') });
    if (!op.kind?.trim()) errs.push({ path: `operations[${i}].kind`, message: msg('agent_spec.validate.op_kind_required') });
  });
  spec.acceptance_criteria.forEach((ac, i) => {
    if (!ac.id?.trim()) errs.push({ path: `acceptance_criteria[${i}].id`, message: msg('agent_spec.validate.ac_id_required') });
  });
  return errs;
}

function FieldLabel({ id }: { id: string }) {
  return <span className="text-xs font-medium text-muted-foreground"><FormattedMessage id={id} /></span>;
}

/** Ensure the 4 spec arrays exist. A served spec MAY omit one — a sparse agent_spec can
 *  arrive with NO `acceptance_criteria` (or without inputs/outputs) — and liveValidate/
 *  render/edits do `.forEach`/`.map`/`[...spread]` on them, which would crash (white-screen)
 *  on undefined. Normalising once on entry keeps every downstream read + edit safe. */
function withSpecArrays(s: AgentSpec): AgentSpec {
  return {
    ...s,
    inputs: s.inputs ?? [],
    outputs: s.outputs ?? [],
    operations: s.operations ?? [],
    acceptance_criteria: s.acceptance_criteria ?? [],
  };
}

export function AgentSpecForm({ sessionId, agentId, initialSpec, onSaved, refreshKey, upstreamColumns }: AgentSpecFormProps) {
  const intl = useIntl();
  const [spec, setSpec] = useState<AgentSpec | null>(initialSpec ? withSpecArrays(initialSpec) : null);
  const [loading, setLoading] = useState(!initialSpec);
  const [saving, setSaving] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  // Canonical 422 error object — rendered via ErrorMessage for resolution text + trace.
  const [saveCanonicalError, setSaveCanonicalError] = useState<unknown>(null);
  // Server-side (422) validator errors — fail-closed: shown inline, no fake success.
  const [serverErrors, setServerErrors] = useState<SpecValidationError[]>([]);
  const [savedNotice, setSavedNotice] = useState<number | null>(null);

  useEffect(() => {
    if (initialSpec) { setSpec(withSpecArrays(initialSpec)); setLoading(false); return; }
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    api.getAgentSpec(sessionId, agentId)
      .then((s) => { if (!cancelled) setSpec(withSpecArrays(s)); })
      .catch((e) => { if (!cancelled) setLoadError(formatApiError(e, intl)); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [sessionId, agentId, initialSpec, intl, refreshKey]);

  const liveErrors = useMemo(() => (spec ? liveValidate(spec, intl) : []), [spec, intl]);

  const patch = useCallback((updater: (s: AgentSpec) => AgentSpec) => {
    setSpec((prev) => (prev ? updater(prev) : prev));
    setServerErrors([]);
    setSavedNotice(null);
    setSaveCanonicalError(null);
  }, []);

  // A fetch-source switch/config save persists IMMEDIATELY server-side (setFetchSource). When
  // the panel returns the rewritten spec, merge ONLY that op back in so other unsaved form edits
  // survive; a bare source switch (dropdown / api panel, no result) re-fetches the spec to
  // reflect the new source. Never blanks the form on a transient fetch error.
  const handleFetchSourceSaved = useCallback((opId: string, res?: FetchSourceSaved) => {
    if (res?.spec) {
      const updated = res.spec.operations.find((o) => o.id === opId);
      if (updated) {
        setSpec((s) => (s ? { ...s, operations: s.operations.map((o) => (o.id === opId ? updated : o)) } : s));
        return;
      }
    }
    api.getAgentSpec(sessionId, agentId)
      .then((s) => setSpec(withSpecArrays(s)))
      .catch(() => { /* keep current spec — a transient fetch error must not blank the form */ });
  }, [sessionId, agentId]);

  const handleSave = useCallback(async () => {
    if (!spec) return;
    setSaving(true);
    setSaveError(null);
    setServerErrors([]);
    setSaveCanonicalError(null);
    try {
      const res = await api.updateAgentSpec(sessionId, agentId, spec);
      setSpec(withSpecArrays(res.spec));
      setSavedNotice(res.version);
      onSaved?.(res.spec, res.version);
    } catch (e) {
      // Fail-closed: a 422 INVALID_SPEC must surface the validator errors inline,
      // never pretend the save succeeded.
      if (e instanceof ApiError && e.status === 422) {
        const specErrs = extractSpecErrors(e.body);
        if (specErrs && specErrs.length > 0) {
          setServerErrors(specErrs);
          setSaveError(null);
        } else {
          // Canonical VALIDATION_ERROR with errors[] — use fieldErrors from presenter.
          const issues = presentApiError(e, intl).fieldErrors;
          setServerErrors(issues.length > 0
            ? issues.map(({ field, message }) => ({ path: field, message }))
            : [{ message: formatApiError(e, intl) }]);
          // Surface the full canonical banner (resolution text + trace) via saveError.
          // We store the error object itself so the render can pass it to ErrorMessage.
          setSaveCanonicalError(e);
        }
      } else {
        setSaveError(formatApiError(e, intl));
      }
    } finally {
      setSaving(false);
    }
  }, [spec, sessionId, agentId, onSaved, intl]);

  if (loading) {
    return (
      <div data-testid="agent-spec-loading" className="flex items-center gap-2 py-6 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        <FormattedMessage id="agent_spec.loading" />
      </div>
    );
  }
  if (loadError || !spec) {
    return (
      <div data-testid="agent-spec-load-error" role="alert" className="rounded-md border border-status-err-text/40 bg-status-err-bg/20 px-3 py-2 text-sm text-status-err-text">
        {loadError || intl.formatMessage({ id: 'agent_spec.load_error' })}
      </div>
    );
  }

  const inputDisabled = saving;

  // Helper: check if a field has server validation error
  const hasServerError = (field: string) =>
    serverErrors.some((e) => e.path === field || e.path === `/${field}`);

  return (
    <form
      data-testid="agent-spec-form"
      className="space-y-5"
      onSubmit={(e) => { e.preventDefault(); void handleSave(); }}
    >
      {/* Identity — name + mission stay the friendly primary surface (OUTSIDE advanced). */}
      <section className="space-y-2">
        <h4 className="text-xs font-semibold uppercase text-muted-foreground">
          <FormattedMessage id="agent_spec.section.identity" />
        </h4>
        <div>
          <FieldLabel id="agent_spec.field.name" />
          <Input
            id="spec-name"
            data-testid="spec-name"
            className="mt-1"
            value={spec.name}
            disabled={inputDisabled}
            onChange={(e) => patch((s) => ({ ...s, name: e.target.value }))}
            aria-invalid={hasServerError("name")}
            aria-describedby={hasServerError("name") ? "spec-name-error" : undefined}
          />
        </div>
        <div>
          <FieldLabel id="agent_spec.field.mission" />
          <textarea
            id="spec-mission"
            data-testid="spec-mission"
            className="mt-1 w-full rounded-md border border-line-soft bg-paper px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            rows={2}
            value={spec.mission}
            disabled={inputDisabled}
            onChange={(e) => patch((s) => ({ ...s, mission: e.target.value }))}
            aria-invalid={hasServerError("mission")}
            aria-describedby={hasServerError("mission") ? "spec-mission-error" : undefined}
          />
        </div>
      </section>

      {/* Op-chain core — the PRIMARY friendly edit surface (rules.md §3.5),
          right after Identity. The SHARED OpChainEditorCore (via AgentOpChainContainer) renders
          its own heading + friendly pickers + add/remove/reorder; an editable picker is offered
          ONLY where the adapter round-trips to IDENTITY (canEditAsPicker), every other op is a
          read-only summary. Controlled: edits flow up and the form persists on Save (PATCH
          /spec) — never the whole-team intake chain, never /intake/confirm. */}
      <AgentOpChainContainer
        spec={spec}
        disabled={inputDisabled}
        onOperationsChange={(ops) => patch((s) => ({ ...s, operations: ops }))}
        upstreamColumns={upstreamColumns}
      />

      {/* Fetch-source surface — the ONE shared dispatcher (FetchSourceConfig) per fetch op:
          source dropdown + matching config panel (api/recording/upload/live). SAME component
          as Đề xuất (AgentOperationsList) + the profile panel — no per-screen fork
          (rules.md §3.5). Persists immediately via setFetchSource. */}
      {spec.operations.filter((o) => o.kind === 'fetch').map((op) => (
        <FetchSourceConfig
          key={op.id}
          sessionId={sessionId}
          agentId={agentId}
          op={op}
          onSaved={(res) => handleFetchSourceSaved(op.id, res)}
        />
      ))}

      {/* Advanced — every technical field (inputs / outputs / tools / iteration / the RAW
          operations editor / acceptance_criteria) behind the collapsed disclosure. */}
      <AgentSpecAdvanced spec={spec} disabled={inputDisabled} patch={patch} />

      {/* Live (client) validation hints */}
      {liveErrors.length > 0 && (
        <div data-testid="spec-live-errors" role="status" className="rounded-md border border-status-warn-bg bg-status-warn-bg/20 px-3 py-2 text-xs text-status-warn-text space-y-0.5">
          {liveErrors.map((e, i) => (
            <div key={i}>{e.path ? `${e.path}: ` : ''}{e.message}</div>
          ))}
        </div>
      )}

      {/* Server (422) validator errors — fail-closed, inline */}
      {serverErrors.length > 0 && (
        <div data-testid="spec-server-errors" role="alert" className="rounded-md border border-status-err-text/40 bg-status-err-bg/20 px-3 py-2 text-sm text-status-err-text space-y-1">
          <p className="font-medium"><FormattedMessage id="agent_spec.invalid_title" /></p>
          {serverErrors.map((e, i) => (
            <div
              key={i}
              id={e.path ? `spec-${e.path.replace(/^\//, "")}-error` : undefined}
              data-testid={`spec-server-error-${i}`}
              className="text-xs"
            >
              {e.path ? <span className="font-mono">{e.path}: </span> : null}{e.message}
            </div>
          ))}
        </div>
      )}

      {saveCanonicalError !== null && (
        <ErrorMessage
          data-testid="spec-save-canonical-error"
          error={saveCanonicalError}
          surface="agent_spec.save"
        />
      )}

      {saveError && (
        <div data-testid="spec-save-error" role="alert" className="rounded-md border border-status-err-text/40 bg-status-err-bg/20 px-3 py-2 text-sm text-status-err-text">
          {saveError}
        </div>
      )}

      {savedNotice !== null && (
        <div data-testid="spec-saved-notice" role="status" className="rounded-md border border-status-ok-bg bg-status-ok-bg/20 px-3 py-2 text-sm text-status-ok-text">
          <FormattedMessage id="agent_spec.saved" values={{ version: savedNotice }} />
        </div>
      )}

      <div className="flex items-center gap-3">
        <Button type="submit" data-testid="spec-save" disabled={saving || liveErrors.length > 0}>
          {saving ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden="true" /> : <Save className="h-4 w-4 mr-1" />}
          <FormattedMessage id="agent_spec.save" />
        </Button>
        <span className="text-xs text-muted-foreground"><FormattedMessage id="agent_spec.version" values={{ version: spec.version }} /></span>
      </div>
    </form>
  );
}
