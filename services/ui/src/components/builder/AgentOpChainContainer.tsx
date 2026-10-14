// AgentOpChainContainer — the per-agent adapter for the ONE shared OpChainEditorCore
// (rules.md §3.5). It wires THIS agent's own spec.operations[] to the
// shared op-chain edit surface, adding full add / remove / reorder on top of the param-edit
// the agent side already had. It is CONTROLLED: the parent (AgentSpecForm Save, or the Đề
// xuất self-save wrapper) owns the spec + persistence; every mutation flows up via
// onOperationsChange(nextOps). Persistence is ALWAYS the existing PATCH /v1/teams/{sid}/
// agents/{id}/spec through that parent — never the whole-team intake-confirm flow, never a
// freshly-minted route (the !248-class whole-team double-surface mistake).
//
// The op SHAPE lives in the SHARED agentOpAdapter (raiseOp / applyPickerEditToLowered /
// freshSpecOp / agentSpecColumns) — this container forks none of it. The verb→picker switch
// + all card chrome live in the SHARED core. This file only: (1) raises each SpecOperation
// to a neutral CoreOp 1:1, (2) snapshots a STABLE editable verdict per op so a transiently-
// empty field mid-edit never unmounts the picker, (3) re-lowers a picker edit and the
// structural add/remove/reorder back into spec.operations.
import { useMemo, useRef, type ReactNode } from 'react';
import { FormattedMessage } from 'react-intl';
import type { AgentSpec, SpecOperation } from '@/types/agent-spec';
import { describeOp } from '@/components/builder/AgentIOFlow';
import {
  raiseOp,
  applyPickerEditToLowered,
  agentSpecColumns,
  freshSpecOp,
  roundTripCheck,
  type Verb,
} from '@/components/builder/agentOpAdapter';
import { OpChainEditorCore, type CoreOp, type AddOpKind, type UploadContext } from '@/pages-next/teamCreation/OpChainEditorCore';
import { AGENT_ADD_OP_KINDS } from '@/pages-next/teamCreation/opChainHelpers';
import { LineageHint } from '@/pages-next/teamCreation/OpRowParts';

export interface AgentOpChainContainerProps {
  spec: AgentSpec;
  disabled?: boolean;
  /** Replace the WHOLE operations[] (the parent persists via PATCH /spec). */
  onOperationsChange: (nextOps: SpecOperation[]) => void;
  readOnly?: boolean;
  /** spec intake-column-provenance-picker R-3: columns available at this agent's INPUT
   *  from upstream agents (produced by prior steps in the graph). Each item carries a
   *  ``sourceLabel`` that the ColumnCombobox displays as the <option label> (e.g.
   *  "bước 9 · từ An Khánh (aggregate)"). When absent, falls back to agentSpecColumns.
   *  The step-ordinal ("bước N") is pre-formatted by the caller from live graph order
   *  so the label updates on reorder without a re-fetch. */
  upstreamColumns?: { column: string; sourceLabel: string }[];
}

// The verbs the agent side edits via a friendly picker. P3 (teams-wizard-coherence) OPENS
// the set to every round-trippable verb: the original six (normalize/derive/group/join/
// reconcile/pivot) PLUS concat-`merge`, the transform rule-verbs `dedupe`/`rename`/`cast`,
// and `filter` (the structured conditions form). `raiseOp().editable` (the deepEqual
// round-trip gate) is the FINAL AUTHORITY; this set is a defensive mirror — a predicate-only
// filter or a concat with an unknown sibling still fails the round-trip and stays read-only.
const AGENT_EDITABLE_VERBS = new Set<Verb>([
  'normalize', 'derive', 'group', 'join', 'reconcile', 'pivot', 'unpivot',
  'merge', 'union', 'dedupe', 'rename', 'cast', 'filter', 'report', 'extract',
]);

// The op.kind a snapshot verb is only ever valid against (drift guard — mirrors
// AgentOpChainView's VERB_EXPECTED_KIND). A cached verdict paired with a live op whose kind
// no longer matches the verb (a stale-cache collision, only reachable via an id-less op the
// type forbids) falls back to read-only rather than re-lowering through the wrong verb.
const VERB_EXPECTED_KIND: Record<Verb, string> = {
  normalize: 'transform',
  filter: 'transform',
  dedupe: 'transform',
  rename: 'transform',
  cast: 'transform',
  derive: 'derive_column',
  group: 'aggregate',
  join: 'merge',
  merge: 'merge',
  union: 'merge',
  reconcile: 'reconcile',
  pivot: 'pivot',
  unpivot: 'unpivot',
  report: 'report',
  extract: 'extract',
};

/**
 * Bugfix teams-new-form-upload-op-affordance: resolve an UploadContext for an op
 * when it matches the ingest identity pass-through pattern C(X):
 *   - agent.archetype === 'form_upload'   (an ingest agent), AND
 *   - op.kind === 'merge' with params.mode === 'concat' (identity pass-through), AND
 *   - agent has some input with source === 'upload' bound to this op's input_ref.
 *
 * When C(X) holds, returns the matching input's facets (name/description/accept/multi)
 * so the shared editor renders UploadReceivePicker in place of MergePicker. When
 * C(X) does not hold, returns undefined and the row falls through to MergePicker
 * (preservation §3.1). The container is the ONLY place C(X) is evaluated — the
 * shared adapter (`agentOpAdapter`) stays context-free and IntakeOpChainContainer
 * (which has no agent context) is untouched.
 */
function resolveUploadContext(spec: AgentSpec, op: SpecOperation): UploadContext | undefined {
  if (spec.archetype !== 'form_upload') return undefined;
  if (op.kind !== 'merge') return undefined;
  const params = (op.params ?? {}) as Record<string, unknown>;
  if (params.mode !== 'concat') return undefined;

  // Prefer the input whose name matches op.input_ref (the ingest wiring in
  // `_intake_build_parts.build_ingest_agent` sets input_ref = `<agent_id>_upload`,
  // which is the same as the upload-source input's name). If op.input_ref is a
  // list (unlikely for ingest) or absent, fall back to the first upload input.
  const ref = typeof op.input_ref === 'string' ? op.input_ref : null;
  const uploadInputs = spec.inputs.filter((i) => i.source === 'upload');
  if (uploadInputs.length === 0) return undefined;

  const matched = ref ? uploadInputs.find((i) => i.name === ref) : undefined;
  const input = matched ?? uploadInputs[0];

  return {
    name: input.name,
    description: typeof (input as { description?: unknown }).description === 'string'
      ? String((input as { description?: unknown }).description)
      : undefined,
    accept: typeof (input as { accept?: unknown }).accept === 'string'
      ? String((input as { accept?: unknown }).accept)
      : undefined,
    // BE convention: `input.type === "file[]"` for a folder / multi-file source,
    // `"table"` for a single-file source (see `_intake_build_parts::build_ingest_agent`).
    multi: input.type === 'file[]',
  };
}

/** The editable verdict for one op, snapshotted at first sight so a transient empty field
 *  mid-edit does NOT flip the card to read-only (which would unmount the picker). */
interface OpVerdict { editable: boolean; verb?: Verb; ruleIndex?: number }

function computeVerdict(op: SpecOperation): OpVerdict {
  const rows = raiseOp(op);
  if (rows.length === 1 && rows[0].editable && rows[0].verb && AGENT_EDITABLE_VERBS.has(rows[0].verb)) {
    return { editable: true, verb: rows[0].verb, ruleIndex: rows[0].ruleIndex };
  }
  return { editable: false };
}

/** A snapshot verdict is editable ONLY when its verb still matches the live op's kind. */
function verdictIsEditable(
  v: OpVerdict,
  op: SpecOperation,
): v is { editable: true; verb: Verb; ruleIndex?: number } {
  return !!v.editable && !!v.verb && VERB_EXPECTED_KIND[v.verb] === op.kind;
}

export function AgentOpChainContainer({ spec, disabled, onOperationsChange, readOnly, upstreamColumns }: AgentOpChainContainerProps) {
  // Merge upstream columns (from the graph provenance) with the agent's own columns;
  // upstream first so a column produced by a prior step is visible even when it is not
  // yet referenced by this agent's own ops. Falls back to agentSpecColumns when absent.
  const columns = useMemo(() => {
    const ownCols = agentSpecColumns(spec);
    if (!upstreamColumns || upstreamColumns.length === 0) return ownCols;
    const seen = new Set(ownCols);
    const extra = upstreamColumns.map((u) => u.column).filter((c) => !seen.has(c));
    return [...extra, ...ownCols];
  }, [spec, upstreamColumns]);

  // Build the column → provenance-label map for the datalist option labels.
  // Extra columns from upstream show their sourceLabel; own columns have no label.
  const columnLabels = useMemo((): Record<string, string> | undefined => {
    if (!upstreamColumns || upstreamColumns.length === 0) return undefined;
    const map: Record<string, string> = {};
    for (const { column, sourceLabel } of upstreamColumns) {
      if (sourceLabel) map[column] = sourceLabel;
    }
    return Object.keys(map).length > 0 ? map : undefined;
  }, [upstreamColumns]);
  const effectiveReadOnly = !!(readOnly || disabled);

  // STABLE editable verdict per op.id, snapshotted on first sight (the BE-produced shape),
  // NOT re-derived every keystroke. Reset when the agent identity changes (the panel is
  // re-pointed, not remounted) so a generic op.id reused across agents can't inherit a stale
  // verdict. Mirrors AgentOpChainView exactly.
  const verdictCache = useRef<Map<string, OpVerdict>>(new Map());
  const cacheOwner = useRef<string | null>(null);
  if (cacheOwner.current !== spec.agent_id) {
    cacheOwner.current = spec.agent_id;
    verdictCache.current = new Map();
  }
  const verdictFor = (op: SpecOperation, i: number): OpVerdict => {
    const key = op.id || `idx_${i}_${op.kind}`;
    const cached = verdictCache.current.get(key);
    if (cached) return cached;
    const v = computeVerdict(op);
    verdictCache.current.set(key, v);
    if (v.editable) roundTripCheck(op); // DEV-only identity assert (no-op in prod)
    return v;
  };

  // ── mutations (all flow up via onOperationsChange; the parent persists) ──
  const handlePatch = (index: number, params: Record<string, unknown>) => {
    const op = spec.operations[index];
    if (!op) return;
    const verdict = verdictFor(op, index);
    if (!verdictIsEditable(verdict, op)) return; // never re-lower a read-only / drifted op
    const next = applyPickerEditToLowered(op, verdict.verb, params, verdict.ruleIndex);
    onOperationsChange(spec.operations.map((o, j) => (j === index ? next : o)));
  };
  const handleAdd = (kind: AddOpKind) => {
    onOperationsChange([...spec.operations, freshSpecOp(kind.op)]);
  };
  const handleRemove = (index: number) => {
    onOperationsChange(spec.operations.filter((_, j) => j !== index));
  };
  const handleMove = (from: number, to: number) => {
    if (from === to || to < 0 || to >= spec.operations.length) return;
    const next = spec.operations.slice();
    const [moved] = next.splice(from, 1);
    next.splice(to, 0, moved);
    onOperationsChange(next);
  };

  // Build one CoreOp per SpecOperation (1:1). verb + editable come from the SNAPSHOT; the
  // picker VALUE (params) uses the LIVE raised params so in-progress edits show. When
  // read-only/saving, force every op to its read-only summary (mirrors the old `!disabled`
  // gate) — the picker re-appears when editing is re-enabled (the snapshot is retained).
  const coreOps: CoreOp[] = spec.operations.map((op, i) => {
    const verdict = verdictFor(op, i);
    const intrinsicallyEditable = verdictIsEditable(verdict, op);
    const editable = !effectiveReadOnly && intrinsicallyEditable;
    let verb: string | null = null;
    let params: Record<string, unknown> = {};
    if (editable && verdict.verb) {
      const rows = raiseOp(op);
      const row = verdict.ruleIndex !== undefined ? rows.find((r) => r.ruleIndex === verdict.ruleIndex) : rows[0];
      params = row?.intake.params ?? {};
      verb = verdict.verb;
    }
    // Bugfix teams-new-form-upload-op-affordance: attach uploadContext when the row
    // is an ingest identity pass-through (C(X)). The core switches from MergePicker
    // to UploadReceivePicker; verdict.verb stays 'merge' so patches still re-lower
    // through the same agentOpAdapter merge path (round-trip guarantees preserved).
    const uploadContext = editable && verb === 'merge' ? resolveUploadContext(spec, op) : undefined;
    return {
      key: op.id || `idx_${i}_${op.kind}`,
      verb,
      params,
      badge: op.kind,
      editable,
      description: op.description,
      summary: describeOp(op.kind, (op.params ?? {}) as Record<string, unknown>),
      uploadContext,
      agentName: spec.name,
    };
  });

  // The friendly "no formula" note (preserved from AgentOpChainView) — shown only when NO op
  // is intrinsically editable (regardless of save state), via the core's headerHint slot.
  const anyEditable = spec.operations.some((op, i) => verdictIsEditable(verdictFor(op, i), op));
  const headerHint = anyEditable ? undefined : (
    <p data-testid="agent-op-no-formula" className="text-xs text-muted-foreground">
      <FormattedMessage id="agent_spec.opchain.no_formula" defaultMessage="Tác nhân này không có công thức xử lý cột." />
    </p>
  );

  // teams-wizard-coherence P4 (lineage): render "← từ Phân tích" on each op that carries a
  // `provenance.intake_idx` back-pointer (stamped by the BE in P2). Injected through the
  // SHARED core's renderOpLead slot — NOT a fork of the core, NOT a 3rd surface. Shows in
  // BOTH Đề xuất (AgentOperationsList) and Đặc tả (AgentSpecForm) since both use this one
  // container. Rendered for read-only ops too (the lineage is informational).
  const renderOpLead = (index: number): ReactNode => (
    <LineageHint provenance={spec.operations[index]?.provenance} testid={`op-lineage-${index}`} />
  );

  return (
    <OpChainEditorCore
      ops={coreOps}
      columns={columns}
      columnLabels={columnLabels}
      readOnly={effectiveReadOnly}
      onPatch={handlePatch}
      onAdd={handleAdd}
      onRemove={handleRemove}
      onMove={handleMove}
      addKinds={AGENT_ADD_OP_KINDS}
      headerHint={headerHint}
      renderOpLead={renderOpLead}
    />
  );
}
