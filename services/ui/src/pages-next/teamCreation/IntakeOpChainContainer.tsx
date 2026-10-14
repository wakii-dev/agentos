// Intake adapter for OpChainEditorCore. Spec: teams-new-intake-mapping-layer.html.
import { useCallback, useMemo, useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { FormattedMessage, useIntl } from 'react-intl';
import { api } from '@/lib/api';
import type { IntakeTransform, SampleColumnsResponse, IntakeDryRunResult, IntakeMapped, SourceSample } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { IntakeOpExtras } from './IntakeOpExtras';
import { IntakeOpLead } from './IntakeOpLead';
import {
  makeOp, insertOp, moveOp, moveBreaksRefs, forwardRefIssues,
  renumberStepRefs, removalRemap, moveRemap,
  columnSuggestions, stepOrg, unionSampleColumns, unionColumnMeta,
} from './opChainHelpers';
import type { TypeMeta, OpKindOption } from './opChainHelpers';
import { IntakeOpChainContainerView } from './IntakeOpChainContainerView';
import { firstConsumerSourceContracts, initializeIntakeOps, intakeCoreOps, intakeOpIssueMessages, resolveIntakeSourceContracts } from './IntakeOpChainContainerDerivations';
import type { OpChainEditorProps } from './IntakeOpChainContainerTypes';
export type { OpChainEditorProps } from './IntakeOpChainContainerTypes';
import { appendMappedForInsertedOp, reindexMappedAfterMove, reindexMappedAfterRemoval } from './IntakeOpChainContainerMapping';
export { appendMappedForInsertedOp, reindexMappedAfterMove, reindexMappedAfterRemoval } from './IntakeOpChainContainerMapping';
import { isValidSlot } from './useSlotSamples';
import { IntakeOpChainFooter, useIntakeSourcePresentation } from './IntakeOpChainFooter';
import { usePrepareIntakeDryRun } from './usePrepareIntakeDryRun';
import { useIntakeOpOpeners } from './useIntakeOpOpeners';

const EMPTY_SOURCE_SAMPLES: Record<string, SourceSample> = {};

export function IntakeOpChainContainer({
  sessionId, transforms, intake, mapped, sampleColumns, sourceSamples, opIssues,
  onConfirmed, onMappedChange, onSampleColumnsChange, onSourceSamplesChange, stepNumberOffset = 0,
}: OpChainEditorProps) {
  const intl = useIntl();
  // The working copy of the op-chain — edited locally, pushed to /confirm on lock.
  const [ops, setOps] = useState<IntakeTransform[]>(() =>
    initializeIntakeOps(transforms, intake));
  // Detected columns per input name (R-05) — grows as the user samples more files.
  const [columns, setColumns] = useState<Record<string, SampleColumnsResponse>>(sampleColumns ?? {});
  const [confirming, setConfirming] = useState(false);
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const [dryRun, setDryRun] = useState<IntakeDryRunResult | null>(null);
  const [reorderError, setReorderError] = useState<string | null>(null);

  const sampleCols = useMemo(() => unionSampleColumns(columns), [columns]);
  const persistedSamples = sourceSamples ?? EMPTY_SOURCE_SAMPLES;
  const sampleColMeta = useMemo(() => unionColumnMeta(columns), [columns]);

  // R-5/R-7: the EDITABLE Tổ (archetype) + Phòng (category) display labels, cached from
  // GET /archetypes, so the org line renders full + editable labels BEFORE a dry-run
  // (keyed by archetype id → {label, category, categoryLabel}). Never hardcoded.
  const { data: agentTypes } = useQuery({
    queryKey: ['archetypes'],
    queryFn: () => api.getArchetypes(),
    staleTime: 5 * 60 * 1000,
  });
  const typeMeta = useMemo<TypeMeta>(() => {
    const m: TypeMeta = {};
    for (const t of agentTypes ?? []) {
      if (t.type_id) {
        m[t.type_id] = { label: t.display_name, category: t.category, categoryLabel: t.category_label };
      }
    }
    return m;
  }, [agentTypes]);
  // archetype id → display_name, for the org line's archetypeGroupLabel fallback (P4 — the
  // Tổ label is resolved by the ONE shared archetypeGroupLabel SoT, same as the Đề xuất badge).
  const displayName = useMemo(
    () => new Map((agentTypes ?? []).filter((t) => t.type_id).map((t) => [t.type_id, t.display_name])),
    [agentTypes],
  );
  const perOp = dryRun?.preview?.per_op;

  const sourceContracts = useMemo(
    () => resolveIntakeSourceContracts(ops, intake),
    [ops, intake],
  );
  const renderSourceContracts = useMemo(
    () => firstConsumerSourceContracts(sourceContracts), [sourceContracts]);

  // Patch one op's params and persist via /confirm (the lock — R-03a). The edit flows
  // through the DETERMINISTIC builder so a filled param clears its readiness issue.
  // CRITICAL: `build_from_mapped` rebuilds from `intake.transforms[].params`, NOT from
  // `overrides`. So we send the WHOLE edited `intake` with the patched `transforms`.
  const commitOps = useCallback(async (next: IntakeTransform[], nextMapped?: IntakeMapped) => {
    setOps(next);
    setConfirming(true);
    setConfirmError(null);
    try {
      const editedIntake: Record<string, unknown> = { ...(intake ?? {}), transforms: next };
      const res = await api.postIntakeConfirm(
        sessionId,
        nextMapped ? { intake: editedIntake, mapped: nextMapped } : { intake: editedIntake },
      );
      if (nextMapped) onMappedChange?.(nextMapped);
      // Bubble the server's persisted (grounded) intake up so the controller adopts it as
      // the single working copy (SoT) — this is what keeps a later source-config / resolve
      // confirm from rebuilding off a stale copy and dropping this just-committed op.
      onConfirmed?.(res.built, res.issues ?? [], res.definition, res.unresolved ?? [], res.intake);
    } catch (e) {
      setConfirmError(formatApiError(e, intl, 'team_creation.intake.error.build_failed'));
    } finally {
      setConfirming(false);
    }
  }, [sessionId, intake, onConfirmed, onMappedChange, intl]);

  // Mutate a single op's params immutably, then commit the whole chain.
  const patchOp = useCallback((index: number, params: Record<string, unknown>) => {
    const next = ops.map((op, i) => (i === index ? { ...op, params } : op));
    const elementRef = `transforms[${index}]`;
    const alreadyMapped = mapped?.mapped?.some((entry) => entry.element_ref === elementRef);
    const nextMapped = mapped && !alreadyMapped
      ? appendMappedForInsertedOp(mapped, index, next[index])
      : undefined;
    void commitOps(next, nextMapped);
  }, [ops, mapped, commitOps]);

  // Removal shifts every later transforms[i] down one index, so the mapped proposal's
  // element_refs MUST be re-indexed in the SAME commit (the builder confirms transforms
  // by index — stale refs would silently drop/build the wrong op).
  const removeOp = useCallback((index: number) => {
    const nextMapped = mapped ? reindexMappedAfterRemoval(mapped, index) : undefined;
    // Renumber every positional step ref (T{n}/transforms[i]) in the SAME commit so a
    // downstream join/derive keeps pointing at the right step after the shift — otherwise a
    // ref like "T4" drifts onto the wrong step (or itself) → "'T4' không tồn tại".
    const nextOps = renumberStepRefs(ops.filter((_, i) => i !== index), removalRemap(index));
    void commitOps(nextOps, nextMapped);
  }, [ops, mapped, commitOps]);

  // Insert a fresh op (chosen kind) AT THE END of the chain and re-confirm so the builder
  // validates it immediately (a fresh op carries the minimal seed params, so the build
  // correctly REFUSES with a precise MISSING_OP_PARAM until the user fills its picker).
  const addOp = useCallback((opKind: OpKindOption) => {
    const inserted = makeOp(opKind);
    const nextMapped = mapped
      ? appendMappedForInsertedOp(mapped, ops.length, inserted)
      : undefined;
    void commitOps(insertOp(ops, inserted), nextMapped);
  }, [ops, mapped, commitOps]);

  // Moving a step keeps the dataflow refs coherent: a move that would push a referenced
  // step to-or-AFTER its consumer is REFUSED (the runtime cannot resolve a forward ref).
  // The refusal surfaces inline (reorderError); a clean move commits + re-confirms.
  const moveOpAt = useCallback((from: number, to: number) => {
    if (to < 0 || to >= ops.length) return;
    if (moveBreaksRefs(ops, from, to)) {
      setReorderError(intl.formatMessage({
        id: 'team_creation.intake.opChain.reorderRefusedRef',
        defaultMessage: 'Không thể chuyển bước này: một bước phía sau đang dùng kết quả của nó.',
      }));
      return;
    }
    setReorderError(null);
    const nextMapped = mapped ? reindexMappedAfterMove(mapped, from, to) : undefined;
    // Reorder shifts positions, so renumber the positional step refs to track each step's
    // NEW index (same remap as reindexMappedAfterMove → refs + mapped stay in lock-step).
    const nextOps = renumberStepRefs(moveOp(ops, from, to), moveRemap(from, to));
    void commitOps(nextOps, nextMapped);
  }, [ops, mapped, commitOps, intl]);

  // ── sample column detection (R-05) ──
  // TD-0002: the actual "call API → merge response into slot state" logic now lives
  // ONLY in `useSlotSamples` (used by `IntakeOpExtras` below, one hook instance per
  // rendered uploader) — this container no longer duplicates it. `onSlotChange` is
  // just the AGGREGATION step: fold each op's own slot into the container-wide
  // `columns` map so cross-op R-3 suggestions (`sampleCols` = union) and the
  // DryRunPanel's `sampleColumns` prop see every sampled source, not only the one
  // the user is currently uploading to.
  const onSlotChange = useCallback((key: string, slot: SampleColumnsResponse | null) => {
    if (!key) return;
    setDryRun(null);
    onSampleColumnsChange?.(key, slot);
    setColumns((prev) => {
      if (slot && isValidSlot(slot)) return { ...prev, [key]: slot };
      const next = { ...prev };
      delete next[key];
      return next;
    });
  }, [onSampleColumnsChange]);

  const hasColumns = sampleCols.length > 0;
  const { contracts: distinctSourceContracts, hasTabularUpload, tabularUploadOnly } =
    useIntakeSourcePresentation(sourceContracts);
  // R-1 dataflow-coherence: any forward `transforms[i]` ref still present surfaces as a
  // slim global check so the user sees WHICH step references an unresolvable output.
  const refIssues = useMemo(() => forwardRefIssues(ops), [ops]);

  // Per-op readiness issues → message(s) per op-index (shown ON the step so the
  // agent-named refusal maps to a visible step) + a Set of invalid indexes (the card
  // alert state). Maps the readiness "An Uyên chưa cấu hình" to the exact red step.
  const opIssueMsgs = useMemo(
    () => intakeOpIssueMessages(opIssues),
    [opIssues],
  );
  const invalidOps = useMemo(() => new Set(opIssueMsgs.keys()), [opIssueMsgs]);

  const { getRegistrar, onUploadHint } = useIntakeOpOpeners();

  const saveSourceUrl = useCallback(async (sourceName: string, url: string) => {
    setConfirming(true);
    setConfirmError(null);
    try {
      const response = await api.putIntakeTestInput(sessionId, sourceName, url, 'source_sample');
      await onSourceSamplesChange?.(response.source_samples);
    } catch (e) {
      setConfirmError(formatApiError(e, intl, 'team_creation.intake.error.build_failed'));
      throw e;
    } finally {
      setConfirming(false);
    }
  }, [sessionId, intl, onSourceSamplesChange]);

  const prepareDryRun = usePrepareIntakeDryRun({ sessionId, intake, ops, mapped, onConfirmed });

  const coreOps = intakeCoreOps(ops, sampleCols, perOp);

  // The per-op LEAD (rendered BEFORE the picker): the R-5 org line + the join-key
  // discovery (join/reconcile only). Placed in the lead slot to keep the historical DOM
  // order (org line then JoinSuggest then picker).
  const renderOpLead = useCallback((i: number): ReactNode => {
    const op = ops[i];
    if (!op) return null;
    return (
      <IntakeOpLead index={i} op={op} org={stepOrg(op, i, perOp, typeMeta)}
        displayName={displayName} issues={opIssueMsgs.get(i)} sessionId={sessionId}
        contracts={sourceContracts[i] ?? []} sourceSamples={persistedSamples}
        onPatch={(params) => patchOp(i, params)} />
    );
  }, [ops, perOp, typeMeta, displayName, sessionId, sourceContracts, persistedSamples, patchOp, opIssueMsgs]);

  // The per-op EXTRAS (rendered AFTER the picker): the R-3 missing-column soft-warn + the
  // R-4 per-source uploader (surfaced on the step that reads a source).
  const renderOpExtras = useCallback((i: number): ReactNode => {
    const op = ops[i];
    if (!op) return null;
    return (
      <IntakeOpExtras
        index={i}
        op={op}
        suggestions={columnSuggestions(sampleCols, perOp, i, ops)}
        columns={columns}
        sessionId={sessionId}
        hasDryRun={!!perOp}
        sourceContracts={renderSourceContracts[i] ?? []}
        sourceUrls={Object.fromEntries((renderSourceContracts[i] ?? []).map(
          (contract) => [contract.sourceName, sourceSamples?.[contract.sourceName]?.value],
        ))}
        onSlotChange={onSlotChange}
        onSourceUrlSave={saveSourceUrl}
        sourceSamples={persistedSamples}
        onSourceSamplesChange={onSourceSamplesChange}
        registerOpener={getRegistrar(i)}
      />
    );
  }, [ops, sampleCols, columns, sessionId, perOp, renderSourceContracts, sourceSamples, persistedSamples, onSlotChange, saveSourceUrl, onSourceSamplesChange, getRegistrar]);

  return (
    <IntakeOpChainContainerView
      ops={coreOps}
      columns={sampleCols}
      columnMeta={sampleColMeta}
      confirming={confirming}
      error={confirmError}
      reorderError={reorderError}
      refIssues={refIssues}
      invalidOps={invalidOps}
      stepNumberOffset={stepNumberOffset}
      onPatch={patchOp}
      onAdd={addOp}
      onRemove={removeOp}
      onMove={moveOpAt}
      onUploadHint={hasTabularUpload ? onUploadHint : undefined}
      headerHint={!hasColumns && hasTabularUpload && (
        <p className="text-xs text-muted-foreground" data-testid="op-chain-no-columns">
          <FormattedMessage
            id="team_creation.intake.opChain.uploadHint"
            defaultMessage="Tải lên một tệp mẫu để chọn cột thật cho join_key / nhóm theo / công thức."
          />
        </p>
      )}
      renderOpLead={renderOpLead}
      renderOpExtras={renderOpExtras}
      footer={<IntakeOpChainFooter
          sessionId={sessionId}
          contracts={distinctSourceContracts}
          tabularUploadOnly={tabularUploadOnly}
          sourceSamples={persistedSamples}
          onDryRun={setDryRun}
          onBeforeRun={prepareDryRun}
        />}
    />
  );
}
