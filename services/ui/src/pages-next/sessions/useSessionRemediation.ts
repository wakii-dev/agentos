/**
 * The opaque-id-only session-remediation flow (MR !394 package 2B, operation 5).
 *
 * The URL carries ONE thing — `?remediation=<id>`. Everything else is server state:
 *
 *  1. **load** the owner-authorized snapshot (`GET /session-remediations/{id}`): action,
 *     source portal, target set, counts, audit timestamps and the resume route all come
 *     from there. A 404/403/409 is rendered through the canonical formatter.
 *  2. **select or capture** a destination login session for the SAME portal (the picker
 *     is filtered client-side for usability; the server is the authority and answers
 *     `409 SOURCE_SYSTEM_MISMATCH` / `403 REMEDIATION_FORBIDDEN` otherwise).
 *  3. **apply** (`POST …/apply` with only `{destination_session_key}`): the server
 *     re-points EVERY target in one transaction and consumes the descriptor.
 *  4. **invalidate/refetch** the session list and the snapshot.
 *  5. **verify** the destination through the probe producer and require
 *     `alive/VERIFIED` — absence of proof is not proof of life.
 *  6. **notify** with a success toast — NO auto-navigation. The verify probe can complete
 *     10–20s after the owner has already moved on (e.g. back to the run to fill inputs), so
 *     navigating them here would yank them out of that page. A background task must never
 *     relocate the user; the toast is the signal and the user returns when ready. (The
 *     server-supplied `return_to` is therefore no longer consumed on the client.)
 *
 * Any failure keeps the flow blocked and renders the typed recommended action of the
 * rows the server sent; nothing is retried silently and nothing is navigated to.
 */
import { useCallback, useMemo, useRef, useState } from 'react';
import type { IntlShape } from 'react-intl';
import { useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import {
  REMEDIATION_PARAM,
  extractSessionOutcomes,
  isVerifiedAlive,
  targetCounts,
  type ProbeOutcome,
  type RemediationApplyResult,
  type RemediationTargetCounts,
  type RunSessionOutcome,
  type SessionRemediation,
} from '@/lib/sessionContracts';
import { sessionKey, type SessionRow } from '../SessionsModel';

export const REMEDIATION_QUERY_KEY = 'session-remediation';

export type RemediationPhase = 'select' | 'applying' | 'verifying' | 'blocked' | 'done';

export interface SessionRemediationFlow {
  id: string;
  snapshot: SessionRemediation | null;
  counts: RemediationTargetCounts | null;
  isLoading: boolean;
  loadError: unknown;
  /** Same-portal, non-revoked candidates (the source session itself excluded). */
  destinations: SessionRow[];
  selectedKey: string;
  select: (key: string) => void;
  /** Capture a brand-new login session for this portal (opens the New Session sheet). */
  captureNew: () => void;
  apply: () => void;
  phase: RemediationPhase;
  /** Typed failure of the apply call or of the post-apply verification. */
  error: unknown;
  /** `session_outcomes[]` rows of a 409 refusal (e.g. a dead/unknown destination). */
  blockingOutcomes: RunSessionOutcome[];
  /** The verification verdict, when one was obtained. */
  verifyOutcome: ProbeOutcome | null;
  verifyAgain: () => void;
  dismiss: () => void;
}

export function useSessionRemediation({
  intl,
  sessions,
  invalidateSessions,
  verify,
  openSheet,
}: {
  intl: IntlShape;
  sessions: SessionRow[];
  /** The adapter's ONE session-list refresh (awaited before the liveness check). */
  invalidateSessions: () => Promise<void> | void;
  verify: (sessionKey: string) => Promise<ProbeOutcome>;
  openSheet: () => void;
}): SessionRemediationFlow | null {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const id = searchParams.get(REMEDIATION_PARAM) ?? '';
  const [selectedKey, setSelectedKey] = useState('');
  const [phase, setPhase] = useState<RemediationPhase>('select');
  const [verifyOutcome, setVerifyOutcome] = useState<ProbeOutcome | null>(null);
  const [verifyError, setVerifyError] = useState<unknown>(null);
  const appliedRef = useRef<RemediationApplyResult | null>(null);

  // Dependent query (TanStack v5 `enabled`): nothing is fetched until the CTA put an id
  // in the URL, and the snapshot is never cached across ids.
  const snapshotQuery = useQuery({
    queryKey: [REMEDIATION_QUERY_KEY, id],
    queryFn: () => api.getSessionRemediation(id),
    enabled: !!id,
    retry: false,
    staleTime: 0,
  });
  const snapshot = snapshotQuery.data ?? null;

  /** Require `alive/VERIFIED` before resuming; anything else stays blocked. */
  const runVerification = useCallback(async (applied: RemediationApplyResult) => {
    setPhase('verifying');
    setVerifyError(null);
    try {
      const outcome = await verify(applied.destination_session_key);
      setVerifyOutcome(outcome);
      if (!isVerifiedAlive(outcome)) {
        setPhase('blocked');
        return;
      }
      setPhase('done');
      // Notify-only, NO auto-navigation (spec session-rebind-ttl-decouple, return-routing):
      // the verify probe can finish 10–20s AFTER the owner has already navigated elsewhere
      // (e.g. back to the run to fill inputs). Calling navigate() here would YANK them out of
      // whatever page they moved to — a background task must never relocate the user. The
      // rebind is server-side complete; the toast is the signal and the user returns to their
      // run when ready. `return_to` is intentionally no longer consumed on the client.
      toast.success(intl.formatMessage({ id: 'remediation.toast.applied' }));
    } catch (error) {
      setVerifyOutcome(null);
      setVerifyError(error);
      setPhase('blocked');
    }
  }, [verify, intl]);

  const applyMutation = useMutation({
    mutationFn: (destinationKey: string) => api.applySessionRemediation(id, destinationKey),
    onSuccess: async (applied) => {
      appliedRef.current = applied;
      // Refetch both boundaries BEFORE believing anything, and await them: the list
      // (bindings moved) and the descriptor (now consumed). Only then is the liveness
      // requirement evaluated, so the UI never resumes on pre-apply data.
      await Promise.all([
        invalidateSessions(),
        queryClient.invalidateQueries({ queryKey: [REMEDIATION_QUERY_KEY, id] }),
      ]);
      await runVerification(applied);
    },
    onError: () => { setPhase('blocked'); },
  });

  const destinations = useMemo(() => {
    if (!snapshot) return [];
    return sessions.filter(
      (s) => s.source_system === snapshot.source_system
        && s.status !== 'revoked'
        && sessionKey(s) !== snapshot.source_session_key,
    );
  }, [sessions, snapshot]);

  const apply = useCallback(() => {
    if (!selectedKey) return;
    setVerifyOutcome(null);
    setVerifyError(null);
    setPhase('applying');
    applyMutation.mutate(selectedKey);
  }, [selectedKey, applyMutation]);

  const verifyAgain = useCallback(() => {
    const applied = appliedRef.current;
    if (applied) void runVerification(applied);
  }, [runVerification]);

  const dismiss = useCallback(() => {
    const next = new URLSearchParams(searchParams);
    next.delete(REMEDIATION_PARAM);
    setSearchParams(next, { replace: true });
  }, [searchParams, setSearchParams]);

  if (!id) return null;
  const error = applyMutation.error ?? verifyError;
  return {
    id,
    snapshot,
    counts: snapshot ? targetCounts(snapshot.binding_targets) : null,
    isLoading: snapshotQuery.isPending,
    loadError: snapshotQuery.error,
    destinations,
    selectedKey,
    select: setSelectedKey,
    captureNew: openSheet,
    apply,
    phase: applyMutation.isPending ? 'applying' : phase,
    error,
    blockingOutcomes: extractSessionOutcomes(error),
    verifyOutcome,
    verifyAgain,
    dismiss,
  };
}
