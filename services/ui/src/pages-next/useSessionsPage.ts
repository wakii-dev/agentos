/**
 * Sessions page data/adapter seam — Stage 12 · Package 2A.3.
 *
 * BEHAVIOR-PRESERVING extraction: every TanStack Query query key, mutation,
 * invalidation, toast, ordering and error path below is the code that used to
 * live inline in the `Sessions.tsx` component body (Stage 7 left the page at
 * 299 LOC with all of its data wiring still inside the component). The page is
 * now a thin consumer of the typed `SessionsPageAdapter`, so Stage 13 (typed
 * session probe + remediation contract) extends THIS module instead of JSX.
 *
 * Nothing here is new semantics: no new endpoint, no new query key, no changed
 * `api.*` signature, no new i18n key.
 */
import { useCallback, useMemo, useRef, useState } from 'react';
import { useIntl } from 'react-intl';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { api, ApiError } from '@/lib/api';
import { qk } from '@/lib/queryKeys'; // TD-0067: shared query-key SoT
import { authToken } from '@/lib/authToken'; // TD-0071a: shared bearer accessor
import { formatApiError } from '@/lib/api-errors';
import { remediationPath } from '@/lib/sessionContracts';
import { sessionDaysUntil } from '@/lib/sessionStatus';
import { useSessionProbe } from './sessions/useSessionProbe';
import { useSessionRemediation } from './sessions/useSessionRemediation';
import {
  FALLBACK_SYSTEMS,
  catalogToSystem,
  resolveSystem,
  sessionKey,
  type BrowserSession,
  type Entity,
  type SessionRow,
  type SessionsPageAdapter,
  type SystemMeta,
} from './SessionsModel';

/** Query keys the Sessions page owns. Sourced from the shared `qk` SoT (TD-0067) so this
 *  adapter and every other producer (RunNew gate, RecordingReview, BindSessionDialog,
 *  AddPortalForm, useSessionNameResolver) stay structurally identical by construction.
 *  Re-exported for existing importers/tests. */
export const SESSIONS_QUERY_KEY = qk.sessions();
export const PORTAL_CATALOG_QUERY_KEY = qk.portalCatalog();

function isResourceConflict(error: unknown): error is ApiError {
  return error instanceof ApiError
    && error.status === 409
    && error.code === 'RESOURCE_CONFLICT';
}

export function useSessionsPage(): SessionsPageAdapter {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  // Bind-intent (arrived from a failed run's "Tạo phiên mới"): the agent the fresh
  // session must bind to + where to return so the user can re-run immediately.
  const bindAgent = searchParams.get('bind_agent') || undefined;
  const returnTo = searchParams.get('return') || undefined;
  // Relogin deep-link from the run-error SessionOutcomesBanner (OQ-4): scroll to and
  // flash the target session tile so the user sees exactly which one to re-login.
  const highlightKey = searchParams.get('highlight') || undefined;
  // Land directly on the create flow when we arrived to make a session for a step.
  const [sheetOpen, setSheetOpen] = useState(!!bindAgent);
  const [browserSession, setBrowserSession] = useState<BrowserSession | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<SessionRow | null>(null);
  const [transferTarget, setTransferTarget] = useState<SessionRow | null>(null);
  const [renameTarget, setRenameTarget] = useState<SessionRow | null>(null);
  // The expired session a re-login is replacing — revoked automatically once the
  // fresh capture succeeds, so re-login overwrites in place instead of leaving the
  // stale row (with its own re-login button) behind.
  const reLoginPrevId = useRef<string | null>(null);
  // Synchronous generation guard for BrowserView callbacks. WebSocket messages can
  // already be queued when the sheet unmounts; only the currently-open session may
  // finalize capture. Close and the first capture both clear this ref atomically.
  const activeBrowserSessionIdRef = useRef<string | null>(null);
  // React state drives disabled labels, while this ref is the synchronous lock. State
  // updates are not atomic across rapid clicks, and there is only ONE BrowserView, so
  // no second origin may start until the current relogin is captured or cancelled.
  const reloggingKeysRef = useRef<Set<string>>(new Set());
  const [reloggingKeys, setReloggingKeys] = useState<Set<string>>(new Set());
  const tryMarkRelogin = useCallback((key: string): boolean => {
    if (!key || reloggingKeysRef.current.size > 0) return false;
    reloggingKeysRef.current.add(key);
    setReloggingKeys(new Set(reloggingKeysRef.current));
    return true;
  }, []);
  const clearRelogin = useCallback((key: string | null) => {
    if (!key || !reloggingKeysRef.current.delete(key)) return;
    setReloggingKeys(new Set(reloggingKeysRef.current));
  }, []);
  const isAdmin = (api.user()?.roles ?? []).includes('platform.admin');

  const { data: sessions = [], isLoading, error, refetch } = useQuery<SessionRow[]>({
    queryKey: SESSIONS_QUERY_KEY,
    queryFn: () => api.listSessions(),
    refetchInterval: 30_000,
  });

  // P5 FE re-wire: source the source-system catalog from GET /portal-catalog
  // (DB SoT) instead of the hardcoded SYSTEMS array. Falls back to the seeded list
  // until the query resolves / if it returns empty so the picker never goes blank.
  const { data: catalog } = useQuery({
    queryKey: PORTAL_CATALOG_QUERY_KEY,
    queryFn: () => api.portalCatalog(),
    staleTime: 5 * 60_000,
  });
  const systems: SystemMeta[] = useMemo(
    () => (catalog && catalog.length > 0 ? catalog.map(catalogToSystem) : FALLBACK_SYSTEMS),
    [catalog],
  );

  /** The single list-refresh used by every mutation/capture path (was five
   *  identical inline `invalidateQueries({ queryKey: ['sessions'] })` calls).
   *  Returns the invalidation promise so a caller that must observe the refetched
   *  list before its next step (the remediation verification) can await it. */
  const invalidateSessions = useCallback(
    () => queryClient.invalidateQueries({ queryKey: SESSIONS_QUERY_KEY }),
    [queryClient],
  );

  /** Land on the capture flow (also the remediation panel's "capture a new session"). */
  const openSheet = useCallback(() => setSheetOpen(true), []);

  // TD-0069 / package 2B: the ONE probe owner. The mutation used to live inside the
  // presentational tile and read a boolean the typed producer no longer emits.
  const probeOwner = useSessionProbe(intl, invalidateSessions);

  const revokeMutation = useMutation({
    mutationFn: (id: string) => api.revokeSession(id),
    onSuccess: (result) => {
      toast.success(intl.formatMessage({ id: 'sessions.toast.revoked' }));
      invalidateSessions();
      // Package 2B: revoke DELETED the bindings that used this session, so the server
      // captured a repair snapshot first and handed back its opaque id (null only for a
      // proven zero-owner session). Open the repair flow with that id and NOTHING else —
      // the action, the target set, the owner and the resume route stay server-side.
      if (result?.remediation_id) {
        navigate(remediationPath(result.remediation_id));
      }
    },
    onError: (e) => toast.error(formatApiError(e, intl)),
  });

  const transferMutation = useMutation({
    mutationFn: ({ id, newOwner }: { id: string; newOwner: string }) =>
      api.transferSessionOwner(id, newOwner),
    onSuccess: (r) => {
      toast.success(intl.formatMessage({ id: 'sessions.toast.transferred' }, { name: r.new_owner }));
      setTransferTarget(null);
      invalidateSessions();
    },
    onError: (e) => toast.error(formatApiError(e, intl)),
  });

  const renameMutation = useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) =>
      api.renameSession(id, name),
    onSuccess: () => {
      toast.success(intl.formatMessage({ id: 'sessions.toast.renamed' }));
      setRenameTarget(null);
      invalidateSessions();
    },
    onError: () => toast.error(intl.formatMessage({ id: 'sessions.toast.renameFailed' })),
  });

  const onCaptured = useCallback(() => {
    const capturedId = browserSession?.id;
    // Ignore duplicate or stale WebSocket `captured` messages (notably one queued
    // before a user-initiated close). Without this guard, a canceled relogin could
    // still bind/supersede its NEW row after cleanup had started.
    if (!capturedId || activeBrowserSessionIdRef.current !== capturedId) return;
    activeBrowserSessionIdRef.current = null;
    setBrowserSession(null);

    // Bind-intent closes the "failed run → create session" loop. For a relogin this
    // MUST run only after atomic supersede succeeds: a RESOURCE_CONFLICT can mean this
    // NEW row lost a cross-tab race and the backend retired it. Binding or navigating
    // to that revoked loser would make the repaired run fail again.
    const bindCapturedSession = (): boolean => {
      if (!bindAgent) return false;
      void api
        .bindSessionAgent(capturedId, bindAgent)
        .then(() => {
          toast.success(intl.formatMessage({ id: 'sessions.toast.boundToAgent' }));
          void invalidateSessions();
          if (returnTo) navigate(returnTo);
        })
        .catch(() => {
          toast.error(intl.formatMessage({ id: 'sessions.toast.bindFailed' }));
          void invalidateSessions();
        });
      return true;
    };

    // If this capture came from a re-login (R-06), inherit-from is the atomic BE
    // supersede. Do not announce success or perform a dependent bind until it resolves:
    // a non-idempotent failure must not masquerade as a successful capture.
    const prev = reLoginPrevId.current;
    reLoginPrevId.current = null;
    if (prev) {
      void api
        .inheritSessionBindings(capturedId, prev)
        .then((r) => {
          toast.success(intl.formatMessage({ id: 'sessions.toast.capturedOk' }));
          if (r?.name_inherited) {
            toast.success(intl.formatMessage({ id: 'sessions.toast.nameInherited' }));
          }
          bindCapturedSession();
        })
        .catch((e) => {
          // Only the canonical 409 RESOURCE_CONFLICT means another atomic supersede
          // already won. The BE retires this losing NEW row, so refetch quietly and do
          // NOT bind it. SOURCE_SYSTEM_MISMATCH and every other error surface normally.
          if (!isResourceConflict(e)) {
            toast.error(formatApiError(e, intl));
          }
        })
        .finally(() => {
          clearRelogin(prev);
          void invalidateSessions();
        });
      return;
    }

    toast.success(intl.formatMessage({ id: 'sessions.toast.capturedOk' }));
    if (!bindCapturedSession()) void invalidateSessions();
  }, [intl, invalidateSessions, browserSession, bindAgent, returnTo, navigate, clearRelogin]);

  const onReLogin = async (s: SessionRow) => {
    const key = sessionKey(s);
    // Gate synchronously BEFORE startSession. React state may not have committed between
    // rapid clicks, and a second origin would overwrite reLoginPrevId/browserSession.
    if (!tryMarkRelogin(key)) return;
    const sys = resolveSystem(s, systems);
    try {
      const r = await api.startSession(
        sys.key,
        `https://${sys.url}`,
        sys.needsEntity ? (s.entity as Entity | null) ?? null : null,
      );
      const id = r.session_id ?? r.key ?? '';
      if (!id) {
        clearRelogin(key);
        toast.error(intl.formatMessage({ id: 'sessions.toast.startFailed' }));
        return;
      }
      // Remember the old row so onCaptured supersedes it once the fresh login is captured.
      reLoginPrevId.current = key;
      activeBrowserSessionIdRef.current = id;
      setBrowserSession({
        id,
        token: authToken() ?? '',
        targetUrl: r.target_url ?? `https://${sys.url}`,
      });
      invalidateSessions();
    } catch (e) {
      clearRelogin(key);
      toast.error(intl.formatMessage({ id: 'sessions.toast.startFailed' }), {
        description: formatApiError(e, intl),
      });
    }
  };

  // An expired target is "removed" (cleanup wording); an active one is "revoked".
  const revokeIsExpired =
    !!revokeTarget && ((sessionDaysUntil(revokeTarget) ?? 1) <= 0);

  // Package 2B: the opaque-id remediation flow (`?remediation=<id>`). It consumes THIS
  // adapter's session list (no second producer) and this adapter's probe owner for the
  // post-apply `alive/VERIFIED` requirement.
  const remediation = useSessionRemediation({
    intl,
    sessions,
    invalidateSessions,
    verify: probeOwner.verify,
    openSheet,
  });

  return {
    isAdmin,
    systems,
    sessions,
    visibleSessions: sessions.filter((s) => s.status !== 'revoked'),
    isLoading,
    error,
    refetch: () => { void refetch(); },
    bindAgent,
    isHighlighted: (s) =>
      !!highlightKey && (s.session_id === highlightKey || s.key === highlightKey),
    probeSession: (s) => probeOwner.probe(sessionKey(s)),
    isProbing: (s) => probeOwner.isProbing(sessionKey(s)),
    // R-06 RC2: true while this session's re-login capture is in-flight → tile disables
    // its re-login button so a second click can't spawn a duplicate successor.
    isRelogging: (s) => reloggingKeys.has(sessionKey(s)),
    remediation,
    sheetOpen,
    openSheet,
    closeSheet: () => setSheetOpen(false),
    browserSession,
    // startSession has already persisted the NEW row before BrowserView opens. Cancelling
    // a relogin must retire that fresh row best-effort; the OLD origin remains untouched.
    closeBrowserSheet: () => {
      const prev = reLoginPrevId.current;
      const freshId = browserSession?.id;
      clearRelogin(prev);
      reLoginPrevId.current = null;
      activeBrowserSessionIdRef.current = null;
      setBrowserSession(null);
      if (prev && freshId) {
        void api
          .revokeSession(freshId)
          .catch((e) => toast.error(formatApiError(e, intl)))
          .finally(() => { void invalidateSessions(); });
      }
    },
    onSessionStarted: (bs) => {
      setSheetOpen(false);
      activeBrowserSessionIdRef.current = bs.id;
      setBrowserSession(bs);
      invalidateSessions();
    },
    onCaptured,
    onReLogin,
    revokeTarget,
    revokeIsExpired,
    requestRevoke: (s) => setRevokeTarget(s),
    cancelRevoke: () => setRevokeTarget(null),
    confirmRevoke: () => {
      if (revokeTarget) {
        revokeMutation.mutate(sessionKey(revokeTarget));
      }
    },
    transferTarget,
    transferPending: transferMutation.isPending,
    requestTransfer: (s) => setTransferTarget(s),
    cancelTransfer: () => setTransferTarget(null),
    confirmTransfer: (newOwner) => {
      if (transferTarget) {
        transferMutation.mutate({ id: sessionKey(transferTarget), newOwner });
      }
    },
    renameTarget,
    renamePending: renameMutation.isPending,
    requestRename: (s) => setRenameTarget(s),
    cancelRename: () => setRenameTarget(null),
    confirmRename: (name) => {
      if (renameTarget) {
        renameMutation.mutate({ id: sessionKey(renameTarget), name });
      }
    },
  };
}
