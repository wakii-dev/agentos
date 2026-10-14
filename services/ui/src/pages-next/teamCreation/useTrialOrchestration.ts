// ── Trial orchestration (Package 3A.3) ──────────────────────────────────────
// The trial slice of the TeamCreation host, extracted VERBATIM: the transient UI
// state of the trial step, the SSE-progress derivations, the publish-gate
// derivation and the run callbacks.
//
// INV-2 holds BY CONSTRUCTION: nothing durable is stored here. Every durable trial
// fact (trialResults, lastTrialMode, the per-mode greens, sampleAvailable,
// publishGateEnforced) is READ from `DraftState` through the arguments and WRITTEN
// only through the host's single `dispatch`. What lives here is exactly what the
// host already held in `useState` — live SSE progress, the selected mode, the re-run
// confirm flags and the bind-session dialog target — none of which survives a reload.
//
// The host calls this at the exact position the trial state used to be declared, so the
// auto-pick effect below keeps its position relative to every other effect on the page —
// effect mount/cleanup order is unchanged. The hooks that used to sit further down the
// host (bind-session dialog state, re-run confirm state, the two derivations and the two
// run callbacks) now run earlier within the same render. That is order-independent: each
// only reads values the host declares above this call, and none of them feeds a host hook
// that runs before it.
import { useCallback, useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from 'react';
import { useIntl } from 'react-intl';
import { useMutation } from '@tanstack/react-query';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { formatApiError, ApiError } from '@/lib/api-errors';
import { friendlyTrialWhere, stripTrialWherePrefix } from '@/lib/trial-errors';
import { buildTrialProblemBody } from './trialProblems';
import {
  evaluatePublishGate,
  type AgentData, type DraftAction, type GraphData, type TrialMode, type TrialResult, type TrialSlice,
} from './draftReducer';

/** One row of the SSE-fed live trial table: agent id + persona name + live status. */
export interface TrialLiveRow { id: string; name: string; status: string }

/** Everything the trial lane needs from the host. Durable trial state arrives as
 *  plain reads of `DraftState`; the only writer handed over is `dispatch`. */
export interface TrialOrchestrationHost {
  sessionId: string | null;
  agents: AgentData[];
  graph: GraphData;
  trialResults: TrialResult[];
  lastTrialMode: TrialMode | null;
  trialModeGreen: TrialSlice['trialModeGreen'];
  sampleAvailable: boolean;
  publishGateEnforced: boolean;
  dispatch: Dispatch<DraftAction>;
  setPhaseError: Dispatch<SetStateAction<unknown>>;
}

export function useTrialOrchestration({
  sessionId,
  agents,
  graph,
  trialResults,
  lastTrialMode,
  trialModeGreen,
  sampleAvailable,
  publishGateEnforced,
  dispatch,
  setPhaseError,
}: TrialOrchestrationHost) {
  const intl = useIntl();
  const trialRequestInFlightRef = useRef(false);
  const { mutateAsync: executeTrial, isPending: trialPending } = useMutation({
    mutationFn: ({ currentSessionId, mode }: { currentSessionId: string; mode: TrialMode }) =>
      api.teamTrial(currentSessionId, mode),
    retry: false,
  });

  // W2 T-2.1: live trial progress fed by the SSE topic (phase_start/progress/
  // phase_complete for phase 'trial'). Maps an agent id → its status as it flips,
  // so the table renders row-by-row WITHOUT waiting for POST /trial to resolve.
  // `trialRunningPhase` is true between phase_start and phase_complete.
  const [trialProgress, setTrialProgress] = useState<Record<string, string>>({});
  const [trialRunningPhase, setTrialRunningPhase] = useState(false);
  // R-13: the trial MODE the user has selected to run. Mode A ('sample') runs the
  // op-chain on the uploaded sample (fast logic check, no browser fetch); Mode B
  // ('real') runs the real flow end-to-end (the definitive publish-gate check).
  // Defaults to 'real' — Mode B is the gate, and when no sample data exists it is the
  // only meaningful mode. When sample data IS present, the picker nudges the user to
  // Mode A first (the two-stage "cho chắc ăn"); we default-select 'sample' once the
  // backend reports sample data (see the effect below), but never override a manual
  // pick. The selected mode is transient UI; the mode that PRODUCED results is durable
  // in the reducer (lastTrialMode) so the gate survives reload.
  const [trialMode, setTrialMode] = useState<TrialMode>('real');
  // Auto-pick Mode A the first time the backend reports sample data, so the user lands
  // on the cheap iteration loop the gate requires first — but only while no trial has
  // run yet (don't yank the toggle out from under a user mid-flow).
  const trialModeAutoPickedRef = useRef(false);
  useEffect(() => {
    if (sampleAvailable && !trialModeAutoPickedRef.current && lastTrialMode === null) {
      setTrialMode('sample');
      trialModeAutoPickedRef.current = true;
    }
  }, [sampleAvailable, lastTrialMode]);

  // Item #1 (Trial UX): a Mode-B trial fetch can fail because the agent's login session
  // is missing/expired. We REUSE the run-page BindSessionDialog (not a parallel CTA) —
  // this holds which agent the session-error CTA targets + whether the dialog is open.
  const [bindTrialAgentId, setBindTrialAgentId] = useState<string | undefined>(undefined);
  const [bindTrialOpen, setBindTrialOpen] = useState(false);

  // W2 T-2.1: live trial rows, derived from the SSE per-agent progress map joined to
  // the agent roster (the event carries `agent_id`; the table shows the persona name).
  // Shown while a trial run is in flight — INCLUDING a re-run over existing results
  // (runTrial clears trialProgress, so rows rebuild from the fresh run's events) —
  // so the table renders row-by-row as each agent flips status, instead of staying a
  // mute spinner until POST /trial resolves. When the run settles, the final
  // table replaces this and reflects the authoritative per-criterion verdicts.
  const liveTrialRows = useMemo(() => {
    return agents
      .filter((a) => a.id in trialProgress)
      .map((a) => ({ id: a.id, name: a.name, status: trialProgress[a.id] }));
  }, [agents, trialProgress]);
  const showLiveTrial = trialRunningPhase && liveTrialRows.length > 0;

  // R-13: the publish/activate gate. Derived in the reducer module (the SoT) from
  // the per-mode green high-water marks (set only by honest runs / the backend's
  // persisted verdict) + whether sample data exists. ENFORCED only when the backend
  // reports the tenant's `teams.publish_gate` flag is ON — the FE disables the
  // button exactly when activate would 409, never harder (one-click back-compat) and
  // never softer (the server stays authoritative regardless). A 'simulated' row
  // NEVER opens it — honest status is the whole point of R-11/R-13.
  const publishGate = useMemo(
    () => (publishGateEnforced
      ? evaluatePublishGate(trialModeGreen, sampleAvailable)
      : { canPublish: true, reason: 'ready' as const }),
    [publishGateEnforced, trialModeGreen, sampleAvailable],
  );

  // R-07/T-10: confirm before re-running (preserves prior results unless user agrees to overwrite)
  const [trialRerunConfirmOpen, setTrialRerunConfirmOpen] = useState(false);
  const [trialSkipConfirmThisSession, setTrialSkipConfirmThisSession] = useState(false);

  const runTrial = useCallback(async (mode: TrialMode) => {
    if (!sessionId || trialRequestInFlightRef.current) return;
    trialRequestInFlightRef.current = true;
    setPhaseError(null);
    // W2 T-2.1: clear any prior live-progress map so a re-run renders fresh rows.
    // The SSE phase_start also clears it, but resetting here makes the table empty
    // the instant the user clicks (before the first event arrives).
    setTrialProgress({});
    setTrialRunningPhase(true);
    try {
      // R-13: POST /trial carries the mode ('sample' | 'real') IN THE BODY — the
      // client MUST send it (the backend defaults an absent mode to 'sample', so a
      // dropped arg would silently run Mode A while the UI records a Mode B green:
      // exactly the false green this lane removes; senior-review [P0] fix). The
      // response rows carry per-agent {status, mode}; the reducer records WHICH mode
      // produced them so the gate keys off a real Mode B green only.
      const res = await executeTrial({ currentSessionId: sessionId, mode });
      // R-4 (spec intake-branch-wiring-trial-gate): a Mode-B trial the backend REFUSED to run
      // because the team is not ready (unresolved source/join picks, or a phantom-column
      // contract block). Surface the TRUE root friendly + point back to the intake step —
      // NOT a misleading mid-chain op error. Record NO green (results stay empty → the gate
      // remains blocked). The finally-block still clears the running flag.
      if (res.not_ready || res.overall_status === 'not_ready') {
        // Surface the canonical issues (BE merges them onto the refusal branch) as a
        // persistent ErrorMessage banner so the user sees what/where/fix per issue. The
        // toast gives a quick summary; the banner carries the structured detail.
        // TD-0100: `canonical_issues` is a declared field on `TrialRunWireData` now — read
        // it typed, no structural cast.
        const canonicalIssues = res.canonical_issues;
        if (canonicalIssues && canonicalIssues.length > 0) {
          // R-4 (TD-0031): the BE stamps each issue's location as ``step:<agent_id>:op:
          // <op_id>`` — a raw op token that must NEVER surface. Map it to the friendly
          // ``An X (bước N)`` the wizard shows (live persona name + graph-derived step
          // ordinal), and strip any inline ``step:…:op:…:`` prefix from the detail. An
          // unknown token → drop the pointer (the field falls back to the friendly code).
          const nodeOrder: string[] = (graph?.nodes ?? []).map((n: { id?: string }) => String(n.id ?? ''));
          const ordinalById: Record<string, number> = {};
          nodeOrder.forEach((nid, i) => { ordinalById[nid] = i + 1; });
          const agentNameById: Record<string, string> = {};
          for (const a of (agents ?? [])) agentNameById[a.id] = a.name;
          const friendlyIssues = canonicalIssues.map(({ code, detail, pointer }) => ({
            code,
            detail: stripTrialWherePrefix(detail) || detail,
            pointer: friendlyTrialWhere(pointer, agentNameById, ordinalById) ?? undefined,
          }));
          // Build a synthetic AppError-like object that ErrorMessage can present via
          // presentApiError — reuse existing normalizeApiErrorBody path by constructing
          // an ApiError whose body is a minimal canonical problem payload.
          const syntheticBody = buildTrialProblemBody(intl, 'not_ready', {
            type: '/problems/workflow-contract-invalid',
            status: 422,
            instance: '/problem-instances/trial-not-ready',
            code: 'WORKFLOW_CONTRACT_INVALID',
            category: 'workflow_contract',
            retryable: false,
            traceId: 'trial-not-ready',
            errors: friendlyIssues.map(({ code, detail, pointer }) => ({
              code,
              detail,
              pointer: pointer ?? null,
            })),
          });
          setPhaseError(new ApiError(422, 'Not Ready', JSON.stringify(syntheticBody)));
        }
        const pending = (res.blocking?.length ?? 0) + (res.unresolved?.length ?? 0);
        toast.error(intl.formatMessage(
          { id: 'team_creation.trial.notReady' },
          { count: pending },
        ));
        dispatch({ type: 'SET_TRIAL', results: [], mode });
        return;
      }
      // Package 3B: the run EXECUTED, but the server refused to persist its verdict —
      // the completion compare-and-set matched no row, because a newer start or an
      // invalidation had already moved the trial authority on while this run was in
      // flight (latest-start-wins). The server wrote NOTHING, so the FE banks NOTHING:
      // no rows (they describe a verdict that does not exist server-side — rendering
      // them would be exactly the silent-wrong this lane removes), no per-mode green,
      // and none of the response's session flags. `SET_TRIAL results: []` with the run's
      // mode is the settled-empty transition: it clears the table and REVOKES that
      // mode's green, leaving the other mode's high-water mark alone. Surfaced through
      // the SAME typed phase-error banner + toast the readiness refusal uses — the
      // existing error/notice surface, no new one.
      if (res.trial_stale) {
        const staleBody = buildTrialProblemBody(intl, 'stale', {
          type: '/problems/conflict',
          status: 409,
          instance: '/problem-instances/trial-stale',
          code: 'TRIAL_STALE',
          category: 'conflict',
          retryable: true,
          traceId: 'trial-stale',
          errors: [],
        });
        setPhaseError(new ApiError(409, 'Conflict', JSON.stringify(staleBody)));
        toast.error(intl.formatMessage({
          id: 'team_creation.trial.stale',
        }));
        dispatch({ type: 'SET_TRIAL', results: [], mode });
        return;
      }
      // Carry the backend's sample-availability + gate-enforcement signals into the
      // reducer so the two-stage rule and the FE-side activate block arm mid-flow.
      if (typeof res.sample_available === 'boolean') {
        dispatch({ type: 'SET_SAMPLE_AVAILABLE', available: res.sample_available });
      }
      if (typeof res.publish_gate_enabled === 'boolean') {
        dispatch({ type: 'SET_PUBLISH_GATE_ENFORCED', enforced: res.publish_gate_enabled });
      }
      dispatch({ type: 'SET_TRIAL', results: res.results, mode });
    } catch (e) {
      setPhaseError(e);
      toast.error(formatApiError(e, intl, 'team_creation.error.trial_failed'));
    } finally {
      // The phase_complete SSE event also clears this; clear here too in case the
      // stream is unavailable so the table never stays stuck in the "running" view.
      setTrialRunningPhase(false);
      trialRequestInFlightRef.current = false;
    }
    // agents + graph?.nodes: used to map a not-ready verdict's raw op location to the
    // friendly "An X (bước N)" label (TD-0031) — the closure must see the live values.
    // dispatch/setPhaseError/executeTrial are in this list ONLY because they now cross
    // the hook boundary: a useReducer dispatch, a useState setter and the useMutation
    // mutateAsync are each referentially stable for the host's lifetime, so listing them
    // cannot change when this callback is recreated (identical to the host's
    // pre-extraction [sessionId, intl, agents, graph?.nodes]).
  }, [sessionId, intl, agents, graph?.nodes, dispatch, setPhaseError, executeTrial]);

  const handleTrial = useCallback(async () => {
    if (!sessionId) return;
    if (trialResults.length > 0 && !trialSkipConfirmThisSession) {
      setTrialRerunConfirmOpen(true);
      return;
    }
    await runTrial(trialMode);
  }, [sessionId, trialResults.length, trialSkipConfirmThisSession, runTrial, trialMode]);

  return {
    // SSE plumbing: the page owns the one stream and forwards its trial events here.
    setTrialProgress,
    setTrialRunningPhase,
    // Selected mode (transient) — the mode that PRODUCED results stays in DraftState.
    trialMode,
    setTrialMode,
    // Derived presentation state.
    liveTrialRows,
    showLiveTrial,
    publishGate,
    trialPending,
    // Re-run confirm.
    trialRerunConfirmOpen,
    setTrialRerunConfirmOpen,
    trialSkipConfirmThisSession,
    setTrialSkipConfirmThisSession,
    // Run callbacks.
    runTrial,
    handleTrial,
    // Bind-session CTA target + dialog.
    bindTrialAgentId,
    setBindTrialAgentId,
    bindTrialOpen,
    setBindTrialOpen,
  };
}
