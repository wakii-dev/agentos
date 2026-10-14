import { useCallback, useEffect, useRef, useState } from 'react';
import { useIntl } from 'react-intl';
import { api } from '@/lib/api';
import type {
  IntakeMapped,
  IntakeReadiness,
  IntakeResponse,
  IntakeTransform,
  SampleColumnsResponse,
  SourceSample,
  Unresolved,
} from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import type { Resolution } from './draftReducer';
import {
  applySourceId,
  extractTransforms,
  kindToSourceId,
  type IntakeSource,
} from './IntakePanelHelpers';

export interface IntakePanelProps {
  sessionId: string;
  doc?: string;
  name?: string;
  onBuilt?: (
    definition: Record<string, unknown>,
    readiness: IntakeReadiness,
  ) => void;
  /** DraftState-owned gaps; this component never keeps a durable copy. */
  unresolved?: Unresolved[];
  onUnresolvedChange?: (unresolved: Unresolved[]) => void;
  onResolutionRecorded?: (
    transformIndex: number,
    resolution: Resolution,
  ) => void;
}

export function useIntakePanelController({
  sessionId,
  doc,
  name,
  onBuilt,
  unresolved,
  onUnresolvedChange,
  onResolutionRecorded,
}: IntakePanelProps) {
  const intl = useIntl();
  const [loading, setLoading] = useState(false);
  const [building, setBuilding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mapped, setMapped] = useState<IntakeMapped | null>(null);
  const [readiness, setReadiness] = useState<IntakeReadiness | null>(null);
  const [transforms, setTransforms] = useState<IntakeTransform[]>([]);
  const [rawIntake, setRawIntake] = useState<Record<string, unknown> | null>(null);
  const rawIntakeRef = useRef<Record<string, unknown> | null>(null);
  const [sampleColumns, setSampleColumns] = useState<
    Record<string, SampleColumnsResponse>
  >({});
  const [sourceSamples, setSourceSamples] = useState<Record<string, SourceSample>>({});
  const [intakeVersion, setIntakeVersion] = useState(0);
  const [capabilityRequest, setCapabilityRequest] = useState<
    IntakeResponse['capability_request']
  >(undefined);
  const [resolving, setResolving] = useState(false);

  const runIntake = useCallback(async () => {
    if (!sessionId) return;
    setLoading(true);
    setError(null);
    try {
      const response = await api.postIntake(sessionId, {
        doc,
        locale: intl.locale,
      });
      setMapped(response.mapped);
      setReadiness(response.readiness ?? response.mapped.readiness);
      setTransforms(extractTransforms(response.intake));
      setRawIntake(response.intake ?? null);
      rawIntakeRef.current = response.intake ?? null;
      setCapabilityRequest(response.capability_request);
      setIntakeVersion((version) => version + 1);
      onUnresolvedChange?.(response.unresolved ?? []);
    } catch (caught) {
      setError(formatApiError(
        caught,
        intl,
        'team_creation.intake.error.run_failed',
      ));
    } finally {
      setLoading(false);
    }
  }, [sessionId, doc, intl, onUnresolvedChange]);

  // Restore-first: re-entry hydrates persisted intake and only extracts when absent.
  const restoreOrRun = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const persisted = await api.getIntake(sessionId);
      const persistedMapped = persisted?.mapped;
      if (
        persisted?.intake
        && persistedMapped
        && Array.isArray(persistedMapped.mapped)
      ) {
        setMapped(persistedMapped);
        const persistedReadiness = persisted.readiness;
        setReadiness(
          persistedReadiness && typeof persistedReadiness.ok === 'boolean'
            ? {
                ok: persistedReadiness.ok,
                issues: persistedReadiness.issues ?? [],
              }
            : persistedMapped.readiness,
        );
        setTransforms(extractTransforms(persisted.intake));
        setRawIntake(persisted.intake ?? null);
        rawIntakeRef.current = persisted.intake ?? null;
        setSampleColumns(persisted.sample_columns ?? {});
        setSourceSamples(persisted.source_samples ?? {});
        setIntakeVersion((version) => version + 1);
        onUnresolvedChange?.(persisted.unresolved ?? []);
        setLoading(false);
        return;
      }
    } catch {
      // Older backends may not expose GET /intake; fresh extraction reports errors.
    }
    setLoading(false);
    await runIntake();
  }, [sessionId, runIntake, onUnresolvedChange]);

  const ranForSessionRef = useRef<string | null>(null);
  useEffect(() => {
    if (!sessionId || ranForSessionRef.current === sessionId) return;
    ranForSessionRef.current = sessionId;
    void restoreOrRun();
  }, [sessionId, restoreOrRun]);

  // SoT adoption: after ANY confirm, replace the working intake copy with the server's
  // persisted (grounded) one. This is the single source of truth — it stops a later
  // controller-level confirm (resolve gap / source-kind / build) from rebuilding off a
  // stale copy and silently dropping an op the op-chain editor just committed (e.g. a
  // freshly-added derive). No-op when the response omits intake (older backend / mock).
  const adoptConfirmedIntake = useCallback((next?: Record<string, unknown> | null) => {
    if (!next || typeof next !== 'object') return;
    rawIntakeRef.current = next;
    setRawIntake(next);
    setTransforms(extractTransforms(next));
  }, []);

  const handleEditorConfirmed = useCallback((
    built: boolean,
    issues: string[],
    _definition?: Record<string, unknown>,
    unresolvedList?: Unresolved[],
    nextIntake?: Record<string, unknown>,
  ) => {
    setReadiness(built ? { ok: true, issues: [] } : { ok: false, issues });
    onUnresolvedChange?.(unresolvedList ?? []);
    // Adopt the op-chain editor's just-persisted intake so the controller's copy stays in
    // sync with the server (prevents the stale-copy overwrite that dropped the derive).
    adoptConfirmedIntake(nextIntake);
  }, [onUnresolvedChange, adoptConfirmedIntake]);

  const handleMappedChange = useCallback((next: IntakeMapped) => {
    setMapped(next);
  }, []);

  const handleSampleColumnsChange = useCallback((key: string, slot: SampleColumnsResponse | null) => {
    setSampleColumns((current) => {
      if (slot) return { ...current, [key]: slot };
      const next = { ...current };
      delete next[key];
      return next;
    });
  }, []);

  const refreshSourceSamples = useCallback(async (samples?: Record<string, SourceSample>) => {
    if (samples) {
      setSourceSamples(samples);
      return;
    }
    const persisted = await api.getIntake(sessionId);
    setSourceSamples(persisted.source_samples ?? {});
  }, [sessionId]);

  const handleConfirm = useCallback(async () => {
    if (!sessionId || !mapped) return;
    setBuilding(true);
    setError(null);
    try {
      const response = await api.postIntakeConfirm(sessionId, {
        // build_intent: this IS the terminal "Dựng đội" action — the only path that
        // should let the backend emit the advance signal + carry the wizard to Propose.
        intake: rawIntakeRef.current ?? rawIntake ?? undefined, mapped, name, build_intent: true,
      });
      adoptConfirmedIntake(response.intake);
      const gaps = response.unresolved ?? [];
      onUnresolvedChange?.(gaps);
      if (response.built && gaps.length === 0) {
        const nextReadiness = response.readiness ?? { ok: true, issues: [] };
        setReadiness(nextReadiness);
        onBuilt?.(response.definition ?? {}, nextReadiness);
      } else if (response.built) {
        setReadiness(response.readiness ?? { ok: true, issues: [] });
      } else {
        setReadiness({ ok: false, issues: response.issues ?? [] });
      }
    } catch (caught) {
      setError(formatApiError(
        caught,
        intl,
        'team_creation.intake.error.build_failed',
      ));
    } finally {
      setBuilding(false);
    }
  }, [sessionId, mapped, rawIntake, name, onBuilt, intl, onUnresolvedChange, adoptConfirmedIntake]);

  const changeRetention = useCallback((index: number, config: Record<string, unknown>) => {
    const current = rawIntakeRef.current;
    if (!current) return;
    const retentions = Array.isArray(current.retentions) ? [...current.retentions] : [];
    const retention = retentions[index];
    retentions[index] = {
      ...(retention && typeof retention === 'object' ? retention : {}),
      ...config,
    };
    const next = { ...current, retentions };
    rawIntakeRef.current = next;
    setRawIntake(next);
  }, []);

  const [savingSourceKind, setSavingSourceKind] = useState<number | null>(null);
  const changeSourceKind = useCallback(async (
    sourceIndex: number,
    sourceId: string,
  ) => {
    const current = rawIntakeRef.current;
    if (!sessionId || !current) return;
    const sources = Array.isArray(current.sources)
      ? current.sources as IntakeSource[]
      : [];
    const currentSource = sources[sourceIndex];
    if (!currentSource || kindToSourceId(currentSource) === sourceId) return;
    const nextIntake = {
      ...current,
      sources: sources.map((source, index) => (
        index === sourceIndex ? applySourceId(source, sourceId) : source
      )),
    };
    rawIntakeRef.current = nextIntake;
    setRawIntake(nextIntake);
    setIntakeVersion((version) => version + 1);
    setSavingSourceKind(sourceIndex);
    setError(null);
    try {
      const response = await api.postIntakeConfirm(sessionId, {
        intake: nextIntake,
        mapped: mapped ?? undefined,
        name,
      });
      adoptConfirmedIntake(response.intake);
      setReadiness(
        response.built
          ? response.readiness ?? { ok: true, issues: [] }
          : { ok: false, issues: response.issues ?? [] },
      );
      onUnresolvedChange?.(response.unresolved ?? []);
    } catch (caught) {
      setError(formatApiError(
        caught,
        intl,
        'team_creation.intake.error.build_failed',
      ));
    } finally {
      setSavingSourceKind(null);
    }
  }, [sessionId, mapped, name, intl, onUnresolvedChange, adoptConfirmedIntake]);

  // Stage one resolution in the working intake and DraftState audit without rebuilding.
  const stageGap = useCallback((gap: Unresolved, resolution: Resolution) => {
    const currentIntake = rawIntakeRef.current;
    if (!currentIntake) return;
    if (resolution.field === 'sheets') {
      // spec excel-multi-sheet-selection R-3: a SOURCE-scoped pick → sources[i].sheets.
      const sources = Array.isArray(currentIntake.sources)
        ? [...currentIntake.sources as unknown[]]
        : [];
      const index = gap.source_index ?? -1;
      if (index < 0 || index >= sources.length) return;
      const source: Record<string, unknown> = { ...(sources[index] as Record<string, unknown>) };
      source.sheets = resolution.sheets;
      if (resolution.sheet_patterns && Object.keys(resolution.sheet_patterns).length > 0) {
        source.sheet_patterns = resolution.sheet_patterns;
      } else {
        delete source.sheet_patterns;
      }
      sources[index] = source;
      const nextIntake = { ...currentIntake, sources };
      rawIntakeRef.current = nextIntake;
      setRawIntake(nextIntake);
      setIntakeVersion((version) => version + 1);
      onResolutionRecorded?.(-(index + 1), resolution);
      return;
    }
    const transforms = Array.isArray(currentIntake.transforms)
      ? [...currentIntake.transforms as unknown[]]
      : [];
    const current: Record<string, unknown> = (
      transforms[gap.transform_index]
      && typeof transforms[gap.transform_index] === 'object'
    )
      ? { ...transforms[gap.transform_index] as Record<string, unknown> }
      : {};
    if (resolution.field === 'from_ref') {
      current.from_ref = resolution.from_ref;
    } else if (resolution.field === 'join_refs') {
      current.left_ref = resolution.left_ref;
      current.right_ref = resolution.right_ref;
    } else {
      const params: Record<string, unknown> = {
        ...(current.params && typeof current.params === 'object'
          ? current.params
          : {}) as Record<string, unknown>,
      };
      params.union_columns = resolution.union_columns;
      if (resolution.as && resolution.as.trim() !== '') params.as = resolution.as;
      else delete params.as;
      current.params = params;
    }
    transforms[gap.transform_index] = current;
    const nextIntake = { ...currentIntake, transforms };
    rawIntakeRef.current = nextIntake;
    setRawIntake(nextIntake);
    setTransforms(extractTransforms(nextIntake));
    setIntakeVersion((version) => version + 1);
    onResolutionRecorded?.(gap.transform_index, resolution);
  }, [onResolutionRecorded]);

  const applyResolutions = useCallback(async () => {
    const currentIntake = rawIntakeRef.current;
    if (!sessionId || !currentIntake) return;
    setResolving(true);
    setError(null);
    try {
      // Resolving a gap (e.g. picking which two sources a new join formula merges) is
      // NON-terminal staging: it validates + persists the working intake but must NOT
      // advance the wizard. build_intent stays false so the backend emits no advance
      // signal, and we do NOT call onBuilt here — only the explicit "Dựng đội" button
      // (handleConfirm) advances to Propose. After the last gap is resolved, readiness
      // flips ok=true and the enabled "Dựng đội" button is the single door forward.
      const response = await api.postIntakeConfirm(sessionId, {
        intake: currentIntake,
        mapped: mapped ?? undefined,
        name,
      });
      adoptConfirmedIntake(response.intake);
      const gaps = response.unresolved ?? [];
      setReadiness(
        response.built
          ? response.readiness ?? { ok: true, issues: [] }
          : { ok: false, issues: response.issues ?? [] },
      );
      onUnresolvedChange?.(gaps);
    } catch (caught) {
      setError(formatApiError(
        caught,
        intl,
        'team_creation.intake.error.build_failed',
      ));
    } finally {
      setResolving(false);
    }
  }, [sessionId, mapped, name, intl, onUnresolvedChange, adoptConfirmedIntake]);

  const resolveSource = useCallback((gap: Unresolved, fromRef: string) => {
    stageGap(gap, { field: 'from_ref', from_ref: fromRef });
  }, [stageGap]);

  const resolveSheets = useCallback((
    gap: Unresolved,
    sheets: string[],
    patterns: Record<string, string>,
  ) => {
    stageGap(gap, { field: 'sheets', sheets, sheet_patterns: patterns });
  }, [stageGap]);

  const resolveJoin = useCallback((
    gap: Unresolved,
    leftRef: string,
    rightRef: string,
  ) => {
    stageGap(gap, {
      field: 'join_refs',
      left_ref: leftRef,
      right_ref: rightRef,
    });
  }, [stageGap]);

  const resolveUnion = useCallback((
    gap: Unresolved,
    params: Record<string, unknown>,
  ) => {
    const columns = Array.isArray(params.union_columns)
      ? params.union_columns.filter(
          (column): column is string => typeof column === 'string',
        )
      : [];
    const asName = typeof params.as === 'string' && params.as.trim() !== ''
      ? params.as
      : undefined;
    stageGap(gap, {
      field: 'union_columns',
      union_columns: columns,
      as: asName,
    });
  }, [stageGap]);

  return {
    intl,
    sessionId,
    unresolved,
    loading,
    building,
    error,
    mapped,
    readiness,
    transforms,
    rawIntake,
    sampleColumns,
    sourceSamples,
    intakeVersion,
    capabilityRequest,
    resolving,
    savingSourceKind,
    runIntake,
    handleEditorConfirmed,
    handleMappedChange,
    handleSampleColumnsChange,
    refreshSourceSamples,
    handleConfirm,
    changeSourceKind,
    changeRetention,
    resolveSource,
    resolveJoin,
    resolveUnion,
    resolveSheets,
    applyResolutions,
  };
}

export type IntakePanelController = ReturnType<typeof useIntakePanelController>;
