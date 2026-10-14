import { useState } from 'react';
import { useIntl } from 'react-intl';
import { Trash2 } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { useBuilderKinds } from '@/hooks/useBuilderKinds';
import type { AgentSpec, SpecOperation, SpecAcceptanceCriterion } from '@/types/agent-spec';

// Extracted operation / acceptance rows so AgentSpecForm stays small (<320 LOC).
// These are controlled rows: they never own state, they patch via callbacks.

/** New ops/criteria need a stable machine id (op.id is read-only afterwards). */
export function autoOpId(spec: AgentSpec, kind: string): string {
  const used = new Set(spec.operations.map((o) => o.id));
  let i = spec.operations.length;
  let id = `op_${i}_${kind}`;
  while (used.has(id)) { i += 1; id = `op_${i}_${kind}`; }
  return id;
}
export function autoAcId(spec: AgentSpec): string {
  const used = new Set(spec.acceptance_criteria.map((a) => a.id));
  let i = spec.acceptance_criteria.length + 1;
  let id = `AC-${i}`;
  while (used.has(id)) { i += 1; id = `AC-${i}`; }
  return id;
}

// OP_KINDS / AC_KINDS are now sourced from the backend agent-spec validator via
// GET /builder/kinds (useBuilderKinds — SoT = the code validator). The hardcoded
// arrays survive only as a fallback inside that hook (FALLBACK_OP_KINDS /
// FALLBACK_AC_KINDS) while the endpoint loads or if it is unreachable.

const selectCls =
  'rounded-md border border-line-soft bg-paper px-2 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

// teams-wizard-coherence P4 (friendly advanced): map common param KEYS → an i18n label id so
// the read-only params preview of a non-picker op reads friendly ("Nguồn", "Dung sai") instead
// of the raw key. GENERIC (key→label, never per-use-case); an unknown key falls back to itself.
const PARAM_KEY_LABEL: Record<string, string> = {
  source: 'agent_spec.param.source',
  url: 'agent_spec.param.url',
  format: 'agent_spec.param.format',
  rules: 'agent_spec.param.rules',
  compare_fields: 'agent_spec.param.compare_fields',
  tolerance: 'agent_spec.param.tolerance',
  on_mismatch: 'agent_spec.param.on_mismatch',
  key: 'agent_spec.param.key',
};

/** "BR-05, BR-06" ⇄ ["BR-05","BR-06"] */
function brToText(brs?: string[]): string {
  return brs && brs.length ? brs.join(', ') : '';
}
function textToBr(v: string): string[] {
  return v.split(',').map((x) => x.trim()).filter(Boolean);
}

/** A free-text input whose VALUE is a string[]. We keep the raw typed text in
 *  local state so incremental typing ("BR-05, " → trailing space/comma) isn't
 *  collapsed by the array round-trip; the parsed array is pushed up on each edit.
 *  Local text re-seeds when the upstream array changes shape (external edit). */
function CsvArrayInput({
  testId, label, value, disabled, placeholder, onChange,
}: {
  testId: string;
  label: string;
  value?: string[];
  disabled?: boolean;
  placeholder?: string;
  onChange: (next: string[]) => void;
}) {
  const canonical = brToText(value);
  const [text, setText] = useState(canonical);
  const [lastCanonical, setLastCanonical] = useState(canonical);
  // Re-seed only when the upstream array changed independently of our own typing.
  if (canonical !== lastCanonical && textToBr(text).join(', ') !== canonical) {
    setText(canonical);
    setLastCanonical(canonical);
  } else if (canonical !== lastCanonical) {
    setLastCanonical(canonical);
  }
  return (
    <Input
      aria-label={label}
      placeholder={placeholder}
      data-testid={testId}
      value={text}
      disabled={disabled}
      onChange={(e) => {
        const raw = e.target.value;
        setText(raw);
        const arr = textToBr(raw);
        setLastCanonical(arr.join(', '));
        onChange(arr);
      }}
    />
  );
}

/** Minimal structured params editor. For `merge` we expose the two fields a user
 *  most often needs to fix (expected_parts + dedupe_key) without re-synthesizing.
 *  For every other kind we render a read-only compact key/value preview so nothing
 *  is silently hidden — but we don't pretend to edit arbitrary nested structures. */
function OpParamsEditor({
  op, index, disabled, onParams,
}: {
  op: SpecOperation;
  index: number;
  disabled?: boolean;
  onParams: (next: Record<string, unknown>) => void;
}) {
  const intl = useIntl();
  const params = (op.params ?? {}) as Record<string, unknown>;

  if (op.kind === 'merge') {
    const expected = params.expected_parts;
    const dedupe = params.dedupe_key;
    const dedupeText = Array.isArray(dedupe) ? dedupe.join(', ') : dedupe == null ? '' : String(dedupe);
    return (
      <div className="grid grid-cols-2 gap-2">
        <label className="flex flex-col gap-1">
          <span className="text-[11px] text-muted-foreground">{intl.formatMessage({ id: 'agent_spec.field.expected_parts' })}</span>
          <Input
            type="number"
            min={0}
            data-testid={`operation-expected-parts-${index}`}
            value={expected === undefined || expected === null ? '' : String(expected)}
            disabled={disabled}
            onChange={(e) => {
              const raw = e.target.value;
              const next = { ...params };
              if (raw === '') delete next.expected_parts;
              else next.expected_parts = Number(raw);
              onParams(next);
            }}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-[11px] text-muted-foreground">{intl.formatMessage({ id: 'agent_spec.field.dedupe_key' })}</span>
          <CsvArrayInput
            testId={`operation-dedupe-key-${index}`}
            label={intl.formatMessage({ id: 'agent_spec.field.dedupe_key' })}
            value={Array.isArray(dedupe) ? (dedupe as string[]) : dedupeText ? [dedupeText] : []}
            disabled={disabled}
            placeholder="txn_id"
            onChange={(keys) => {
              const next = { ...params };
              if (keys.length === 0) delete next.dedupe_key;
              else next.dedupe_key = keys;
              onParams(next);
            }}
          />
        </label>
      </div>
    );
  }

  // Other kinds: read-only compact preview (NOT a raw JSON dump). P4: each param key is
  // shown with its FRIENDLY label when known (PARAM_KEY_LABEL), else the raw key.
  const entries = Object.entries(params);
  if (entries.length === 0) return null;
  const fmt = (v: unknown): string => {
    if (Array.isArray(v)) return v.map((x) => (typeof x === 'object' ? JSON.stringify(x) : String(x))).join(', ');
    if (v && typeof v === 'object') return JSON.stringify(v);
    return String(v);
  };
  return (
    <div data-testid={`operation-params-preview-${index}`} className="rounded-md bg-paper-2 px-2 py-1.5 text-[11px] space-y-0.5">
      <span className="text-[10px] uppercase tracking-wide text-muted-foreground">{intl.formatMessage({ id: 'agent_spec.params.title' })}</span>
      {entries.map(([k, v]) => {
        const labelId = PARAM_KEY_LABEL[k];
        const label = labelId ? intl.formatMessage({ id: labelId, defaultMessage: k }) : k;
        return (
          <div key={k} className="flex gap-2">
            <span className="text-muted-foreground shrink-0">{label}:</span>
            <span className="text-ink break-all font-mono">{fmt(v)}</span>
          </div>
        );
      })}
    </div>
  );
}

export function OperationRowEditor({
  op, index, disabled, onChange, onRemove,
}: {
  op: SpecOperation;
  index: number;
  disabled?: boolean;
  onChange: (next: SpecOperation) => void;
  onRemove: () => void;
}) {
  const intl = useIntl();
  const { op_kinds } = useBuilderKinds();
  // Always include the current kind so an existing spec never loses its selection
  // if the kind isn't (yet) in the fetched catalog.
  const opKinds = op.kind && !op_kinds.includes(op.kind) ? [op.kind, ...op_kinds] : op_kinds;
  return (
    <div data-testid={`operation-row-${index}`} className="rounded-md border border-line-soft p-2 space-y-2">
      {/* Human-readable description FIRST — the op id (op_0_merge) is a machine ref. */}
      <div className="flex items-center gap-2">
        <span className="text-[11px] font-semibold text-muted-foreground w-12 shrink-0">{index + 1}.</span>
        <Input
          aria-label={intl.formatMessage({ id: 'agent_spec.field.op_description' })}
          placeholder={intl.formatMessage({ id: 'agent_spec.field.op_description' })}
          className="font-medium"
          value={op.description ?? ''}
          disabled={disabled}
          onChange={(e) => onChange({ ...op, description: e.target.value })}
        />
      </div>
      <div className="flex gap-2 items-center">
        {/* op.id is a machine reference — display-only, auto-kept. */}
        <span
          data-testid={`operation-id-${index}`}
          className="font-mono text-xs text-muted-foreground px-2 py-2 truncate min-w-0"
          title={op.id}
        >
          {op.id || '—'}
        </span>
        <select
          aria-label={intl.formatMessage({ id: 'agent_spec.field.op_kind' })}
          data-testid={`operation-kind-${index}`}
          value={op.kind}
          disabled={disabled}
          className={selectCls}
          onChange={(e) => onChange({ ...op, kind: e.target.value })}
        >
          {opKinds.map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
        <Button
          type="button" size="icon" variant="ghost"
          aria-label={intl.formatMessage({ id: 'agent_spec.remove' })}
          data-testid={`remove-operation-${index}`} disabled={disabled} onClick={onRemove}
        >
          <Trash2 className="h-3.5 w-3.5" />
        </Button>
      </div>
      {Array.isArray(op.input_ref) ? (
        // A multi-source merge references SEVERAL inputs (a list). Editing it as a
        // single string would silently collapse the list and break the wiring, so
        // show it read-only as chips. (Re-point it by re-proposing / chat edit.)
        <div
          data-testid={`operation-inputref-${index}`}
          className="flex flex-wrap items-center gap-1.5 rounded-md border border-line-soft px-2 py-1.5 text-xs text-muted-foreground"
        >
          <span>{intl.formatMessage({ id: 'agent_spec.field.input_ref' })}:</span>
          {op.input_ref.map((r) => (
            <span key={r} className="rounded bg-surface-muted px-1.5 py-0.5 font-mono text-ink">{r}</span>
          ))}
        </div>
      ) : (
        <Input
          aria-label={intl.formatMessage({ id: 'agent_spec.field.input_ref' })}
          placeholder={intl.formatMessage({ id: 'agent_spec.field.input_ref' })}
          data-testid={`operation-inputref-${index}`}
          value={op.input_ref ?? ''}
          disabled={disabled}
          onChange={(e) => onChange({ ...op, input_ref: e.target.value })}
        />
      )}
      <CsvArrayInput
        testId={`operation-sourcebr-${index}`}
        label={intl.formatMessage({ id: 'agent_spec.field.source_br' })}
        placeholder={intl.formatMessage({ id: 'agent_spec.field.source_br' })}
        value={op.source_br}
        disabled={disabled}
        onChange={(arr) => onChange({ ...op, source_br: arr })}
      />
      <OpParamsEditor op={op} index={index} disabled={disabled} onParams={(next) => onChange({ ...op, params: next })} />
    </div>
  );
}

export function AcceptanceRowEditor({
  ac, index, disabled, onChange, onRemove,
}: {
  ac: SpecAcceptanceCriterion;
  index: number;
  disabled?: boolean;
  onChange: (next: SpecAcceptanceCriterion) => void;
  onRemove: () => void;
}) {
  const intl = useIntl();
  const { ac_kinds } = useBuilderKinds();
  const acKinds = ac.kind && !ac_kinds.includes(ac.kind) ? [ac.kind, ...ac_kinds] : ac_kinds;
  return (
    <div data-testid={`acceptance-row-${index}`} className="rounded-md border border-line-soft p-2 space-y-2">
      <div className="flex gap-2 items-center">
        <Input
          aria-label={intl.formatMessage({ id: 'agent_spec.field.ac_id' })}
          placeholder={intl.formatMessage({ id: 'agent_spec.field.ac_id' })}
          data-testid={`acceptance-id-${index}`}
          value={ac.id}
          disabled={disabled}
          onChange={(e) => onChange({ ...ac, id: e.target.value })}
        />
        <select
          aria-label={intl.formatMessage({ id: 'agent_spec.field.ac_kind' })}
          data-testid={`acceptance-kind-${index}`}
          value={ac.kind}
          disabled={disabled}
          className={selectCls}
          onChange={(e) => onChange({ ...ac, kind: e.target.value })}
        >
          {acKinds.map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
        <Button
          type="button" size="icon" variant="ghost"
          aria-label={intl.formatMessage({ id: 'agent_spec.remove' })}
          data-testid={`remove-acceptance-${index}`} disabled={disabled} onClick={onRemove}
        >
          <Trash2 className="h-3.5 w-3.5" />
        </Button>
      </div>
      <Input
        aria-label={intl.formatMessage({ id: 'agent_spec.field.ac_expect' })}
        placeholder={intl.formatMessage({ id: 'agent_spec.field.ac_expect' })}
        data-testid={`acceptance-expect-${index}`}
        value={ac.expect ?? ''}
        disabled={disabled}
        onChange={(e) => onChange({ ...ac, expect: e.target.value })}
      />
      <CsvArrayInput
        testId={`acceptance-sourcebr-${index}`}
        label={intl.formatMessage({ id: 'agent_spec.field.source_br' })}
        placeholder={intl.formatMessage({ id: 'agent_spec.field.source_br' })}
        value={ac.source_br}
        disabled={disabled}
        onChange={(arr) => onChange({ ...ac, source_br: arr })}
      />
    </div>
  );
}
