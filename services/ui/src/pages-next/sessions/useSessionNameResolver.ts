/**
 * ONE shared resolver: session key → human display name (session-name-continuity R-03/R-04).
 *
 * The redacted `session_outcomes[]` wire row deliberately carries no session name
 * (MR394 package 2B), so a refusal surface can only print the bare `sess_ab12cd34…`.
 * Every surface that renders such a row needs the SAME way to recover a friendly name —
 * so this is that single place (SoT), instead of each banner reinventing a fallback.
 *
 * Two-tier resolve (no whole-list broadening — see spec §4.4.1):
 *   1. FAST PATH — read the `['sessions']` query cache the app already holds (active /
 *      expired sessions the user has open). No fetch for keys already present.
 *   2. TARGETED FETCH — keys NOT in the cache (notably REVOKED sessions, which the
 *      default `/sessions` list omits) are resolved one-by-one via `GET /sessions/{id}`
 *      (`api.getSession`), which returns the name even for a revoked session. Bounded to
 *      exactly the keys in view (the handful of outcomes in a banner) and cached under
 *      `['session', key]`, so it never bloats the 30s-polled list nor grows with the
 *      revoked-session history.
 *
 * A key that resolves to nothing (query failed / not owned) falls back to the bare key
 * at the call site. No new field crosses the BE boundary and nothing is disclosed that
 * the user could not already see on /sessions; the redaction stays intact.
 */
import { useMemo } from 'react';
import { useQueries, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api';
import { qk } from '@/lib/queryKeys';
import type { SessionRow } from '../SessionsModel';

/** Source the session-list key from the shared `qk` SoT (TD-0067). `queryKeys` is a leaf
 *  module, so this hook still avoids importing the page module while removing the drift
 *  risk of a re-typed literal. */
const SESSIONS_QUERY_KEY = qk.sessions();

/**
 * @param keys the session keys the caller needs names for (e.g. the `session_key` of
 *   every outcome row it will render). Keys already resolvable from the cache cost
 *   nothing; the rest are fetched targeted. Defaults to `[]` (fast-path only).
 * @returns `(session_key) => name | undefined` — stable per resolved snapshot.
 */
export function useSessionNameResolver(
  keys: string[] = [],
): (sessionKey: string) => string | undefined {
  const queryClient = useQueryClient();
  const sessions = queryClient.getQueryData<SessionRow[]>(SESSIONS_QUERY_KEY);

  // Fast-path map from the list the app already holds (active / expired sessions).
  const fastMap = useMemo(() => {
    const byKey = new Map<string, string>();
    for (const s of sessions ?? []) {
      const name = s.name?.trim();
      if (!name) continue;
      if (s.session_id) byKey.set(s.session_id, name);
      if (s.key) byKey.set(s.key, name);
    }
    return byKey;
  }, [sessions]);

  // Stable, de-duplicated signature of the requested keys so the query set doesn't churn
  // when the caller passes a freshly-mapped array of the same keys each render.
  const keySig = useMemo(
    () => Array.from(new Set(keys.filter(Boolean))).sort().join('|'),
    [keys],
  );

  // Keys the fast-path can't resolve (e.g. revoked sessions omitted from the list).
  const missing = useMemo(
    () => (keySig ? keySig.split('|') : []).filter((k) => !fastMap.has(k)),
    [keySig, fastMap],
  );

  const results = useQueries({
    queries: missing.map((key) => ({
      queryKey: ['session', key] as const,
      queryFn: () => api.getSession(key),
      staleTime: 5 * 60_000,
      retry: false,
    })),
  });

  return useMemo(() => {
    const byKey = new Map(fastMap);
    results.forEach((r, i) => {
      const name = (r.data as { name?: string } | undefined)?.name?.trim();
      if (name) byKey.set(missing[i], name);
    });
    return (sessionKey: string) => byKey.get(sessionKey) || undefined;
  }, [fastMap, results, missing]);
}
