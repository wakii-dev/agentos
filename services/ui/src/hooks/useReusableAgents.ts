import { useQuery } from '@tanstack/react-query';
import { api, type ReusableAgent } from '@/lib/api';

/**
 * Reusable-agent catalog for the teams/new "Dùng agent có sẵn" picker at the
 * Đề xuất step (spec teams-new-agent-reuse).
 *
 * Wraps `GET /v1/teams/reuse/agents?archetype=` — previously-built agents (from
 * activated workflows) the caller may reuse, filtered to a single archetype so a
 * fetch card only offers fetch agents. Scope (platform | tenant | user) is enforced
 * server-side.
 *
 * The response carries `enabled` (the `AGENTOPS_AGENT_REUSE_ENABLED` kill-switch): when
 * false the picker hides ENTIRELY. To know `enabled` BEFORE the user opens the dropdown,
 * this fetches as soon as a valid `archetype` exists (not gated on open). React Query
 * dedups by `['reusable-agents', archetype]`, so N cards of the same archetype share ONE
 * request (a propose screen has only a few distinct archetypes).
 */
export function useReusableAgents(archetype: string | undefined, enabled = true) {
  const query = useQuery<{ enabled: boolean; scope: string; agents: ReusableAgent[] }>({
    queryKey: ['reusable-agents', archetype],
    queryFn: () => api.listReusableAgents(archetype as string),
    enabled: enabled && !!archetype,
    staleTime: 60_000, // the activated-workflow set changes rarely within a session
  });

  return {
    ...query,
    agents: query.data?.agents ?? [],
    scope: query.data?.scope,
    // Feature-enabled flag: undefined while loading (treat as enabled so the picker
    // doesn't flash-hide); explicit false ⇒ hide the picker.
    featureEnabled: query.data?.enabled,
  };
}
