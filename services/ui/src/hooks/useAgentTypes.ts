import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api';
import type { Archetype } from '@/types/api';

/**
 * Shared hook for the DB/registry-backed agent-type (archetype) catalog
 * (config-sot P5 — FE re-wire).
 *
 * Wraps `GET /archetypes` (api.getArchetypes — the runtime archetype registry,
 * any authenticated caller) in react-query so consumers read the source-of-truth
 * archetype set instead of a hardcoded list. TeamCreation uses this for the set of
 * valid archetypes + their display/group labels; per-archetype *styling* (badge
 * colors) stays local, keyed by archetype id with a default for unknown ids so a
 * newly-registered archetype renders gracefully without an FE deploy.
 */
export function useAgentTypes() {
  const query = useQuery<Archetype[]>({
    queryKey: ['archetypes'],
    queryFn: () => api.getArchetypes(),
    staleTime: 5 * 60_000, // archetype registry changes only on redeploy
  });

  const agentTypes = query.data ?? [];

  // Sorted, de-duplicated archetype ids present in the registry.
  const archetypeIds = Array.from(new Set(agentTypes.map((t) => t.type_id))).sort();

  // type_id → display_name lookup (for group labels / picker text).
  const displayName = new Map(agentTypes.map((t) => [t.type_id, t.display_name]));

  return { ...query, agentTypes, archetypeIds, displayName };
}
