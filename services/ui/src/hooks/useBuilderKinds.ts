import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import type { BuilderKinds } from '@/types/api';

/**
 * Shared hook for the builder palette kinds (sot-closeout A1 — `GET /builder/kinds`).
 *
 * The op/ac kinds + runtime step types are READ FROM the agent-spec validator's own
 * definitions on the backend (SoT = the code validator), so the FE builder palette
 * stops hardcoding them. This hook is the FE entry point: the live list comes from
 * the API; the constants below survive ONLY as a fallback while loading or if the
 * endpoint is unreachable, so the builder never breaks.
 *
 * Implementation note: this deliberately uses a module-level cache + `useEffect`
 * (NOT react-query) so the embeddable builder components (AgentSpecRows, rendered
 * inside AgentSpecForm) stay usable without imposing a QueryClient on their tree —
 * mirroring the ToolPicker precedent. The module cache gives cross-mount caching.
 */

// ── Fallbacks (were the hardcoded arrays — now the source is the API) ──────────
// Mirror the backend agent-spec validator's allowed operation + acceptance kinds
// and the runtime DSL step vocabulary. Used only until /builder/kinds resolves or
// if it is unreachable. Keep roughly in sync with the validator as a safety net.
export const FALLBACK_OP_KINDS = [
  'merge', 'transform', 'reconcile', 'detect', 'report', 'fetch', 'aggregate',
] as const;
export const FALLBACK_AC_KINDS = [
  'output_schema', 'no_nulls', 'invariant', 'row_count', 'value_range', 'custom',
] as const;
export const FALLBACK_STEP_TYPES = [
  'fetch', 'transform', 'reconcile', 'detect', 'report', 'notify', 'approval', 'mapping',
] as const;
export const FALLBACK_FETCH_SOURCES = ['recording', 'upload', 'api', 'live', 'url'] as const;

const FALLBACK: BuilderKinds = {
  op_kinds: [...FALLBACK_OP_KINDS],
  ac_kinds: [...FALLBACK_AC_KINDS],
  step_types: [...FALLBACK_STEP_TYPES],
  fetch_sources: [...FALLBACK_FETCH_SOURCES],
};

// Module-level cache so the kinds are fetched once and reused across every builder
// mount in the session (a process-level memo; the catalog is a platform contract).
let cache: BuilderKinds | null = null;
let inflight: Promise<BuilderKinds> | null = null;

function load(): Promise<BuilderKinds> {
  if (cache) return Promise.resolve(cache);
  if (inflight) return inflight;
  // Guard the call itself (not just the promise) so a missing/throwing client
  // (e.g. a partial mock) degrades to the fallback instead of crashing the effect.
  inflight = Promise.resolve()
    .then(() => api.getBuilderKinds())
    .then((res) => {
      // Defensive: only adopt non-empty arrays; otherwise keep the fallback so a
      // malformed/empty payload can never blank out the palette.
      const next: BuilderKinds = {
        op_kinds: res.op_kinds?.length ? res.op_kinds : FALLBACK.op_kinds,
        ac_kinds: res.ac_kinds?.length ? res.ac_kinds : FALLBACK.ac_kinds,
        step_types: res.step_types?.length ? res.step_types : FALLBACK.step_types,
        fetch_sources: res.fetch_sources?.length ? res.fetch_sources : FALLBACK.fetch_sources,
      };
      cache = next;
      return next;
    })
    .catch(() => FALLBACK) // unreachable endpoint → graceful fallback, never throw
    .finally(() => { inflight = null; });
  return inflight;
}

/** Test-only: reset the module cache so each test sees a fresh fetch. */
export function __resetBuilderKindsCache(): void {
  cache = null;
  inflight = null;
}

export interface UseBuilderKindsResult extends BuilderKinds {
  loading: boolean;
}

export function useBuilderKinds(): UseBuilderKindsResult {
  // Seed from the module cache so a re-mount renders the real list with no flash.
  const [kinds, setKinds] = useState<BuilderKinds>(() => cache ?? FALLBACK);
  const [loading, setLoading] = useState(() => cache === null);

  useEffect(() => {
    if (cache) { setKinds(cache); setLoading(false); return; }
    let cancelled = false;
    setLoading(true);
    load()
      .then((res) => { if (!cancelled) setKinds(res); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);

  return { ...kinds, loading };
}
