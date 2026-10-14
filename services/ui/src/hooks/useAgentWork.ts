import { useEffect } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api';
import { connectSSE } from '@/lib/sse';
import type { AgentWorkResponse } from '@/types/agent-work';
import { TERMINAL_RUN_STATUSES } from '@/types/agent-work';

/**
 * useAgentWork — fetches the augmented work-graph response and keeps it fresh
 * via SSE (with a 5s polling fallback for runs that are still in progress).
 *
 * Plan ref: docs/plans/run-detail-multi-agent-ux-plan.html §9.2.
 */
export function useAgentWork(runId: string | undefined) {
  const qc = useQueryClient();

  const query = useQuery<AgentWorkResponse>({
    queryKey: ['agent-work', runId],
    queryFn: () => api.getAgentWork(runId!) as Promise<AgentWorkResponse>,
    enabled: !!runId,
    refetchInterval: (q) => {
      const status = (q.state.data as AgentWorkResponse | undefined)?.status ?? '';
      return TERMINAL_RUN_STATUSES.has(status) ? false : 5000;
    },
  });

  // Senior review [P2] — depend on a boolean (isTerminal) instead of the raw
  // status string so the effect doesn't tear down + reopen the SSE channel on
  // every node-level data change. We only want to (re)open when the run
  // transitions in/out of a terminal state or when runId changes.
  const isTerminal = TERMINAL_RUN_STATUSES.has(query.data?.status ?? '');

  useEffect(() => {
    if (!runId || isTerminal) return;

    const disconnect = connectSSE({
      url: `/api/runs/${runId}/events`,
      onMessage: (evt) => {
        const evtName = (evt as { event?: string }).event ?? '';
        if (evtName === 'agent.transitioned' || evtName.startsWith('run.')) {
          qc.invalidateQueries({ queryKey: ['agent-work', runId] });
          qc.invalidateQueries({ queryKey: ['run', runId] });
        }
      },
      onError: () => {
        // Polling fallback already covers this — quiet swallow.
      },
    });
    return () => {
      try { disconnect(); } catch { /* ignore */ }
    };
  }, [runId, isTerminal, qc]);

  return query;
}
