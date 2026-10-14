// ── Trial results table (Package 3A.3) ──────────────────────────────────────
// Moved VERBATIM out of TeamCreation.tsx (whitespace-only re-indent); the output
// column moved on into TrialResultOutputCell. A 'simulated' row stays visually
// distinct from a real pass — it never opens the publish gate.
import { FormattedMessage, useIntl } from 'react-intl';
import { AlertTriangle, MinusCircle } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Table, TableHeader, TableBody, TableHead, TableRow, TableCell } from '@/components/ui/table';
import { trialStatusLabel, formatTrialDuration } from './trialFormat';
import { TrialResultOutputCell } from './TrialResultOutputCell';
import type { AgentData, TrialResult } from './draftReducer';

export interface TrialResultsTableProps {
  trialResults: TrialResult[];
  showLiveTrial: boolean;
  agents: AgentData[];
  trialBatchByName: Map<string, { batch: number; concurrent: boolean }>;
  onOpenSpec: (agent: AgentData, trigger: HTMLElement) => void;
  onBindSession: (agentId: string | undefined) => void;
}

export function TrialResultsTable({ trialResults, showLiveTrial, agents, trialBatchByName, onOpenSpec, onBindSession }: TrialResultsTableProps) {
  const intl = useIntl();
  return (
    <>
      {/* Hidden while a (re-)run is streaming live progress so stale verdicts
          from the PREVIOUS run never sit next to the new run's rows. */}
      {trialResults.length > 0 && !showLiveTrial && (
        <div className="overflow-x-auto">
        {/* R-06/T-09: Simulated-mode banner so users don't mistake trial for real execution */}
        {trialResults.some((r) => r.mode === 'simulated' || r.status === 'simulated') && (
          <div
            data-testid="trial-simulated-banner"
            role="status"
            className="mt-4 rounded-md border border-status-warn-bg bg-status-warn-bg/30 px-3 py-2 text-sm text-status-warn-text"
          >
            <FormattedMessage id="team_creation.trial.mode_simulated_banner" />
          </div>
        )}
        <Table data-testid="trial-results" className="mt-3">
          <TableHeader>
            <TableRow>
              <TableHead><FormattedMessage id="team_creation.trial.agent" /></TableHead>
              <TableHead><FormattedMessage id="team_creation.trial.status" /></TableHead>
              <TableHead><FormattedMessage id="team_creation.trial.duration" /></TableHead>
              <TableHead><FormattedMessage id="team_creation.trial.output" /></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {trialResults.map((r) => {
              const simulated = r.mode === 'simulated' || r.status === 'simulated';
              const skipped = r.mode === 'skipped' || r.status === 'skipped';
              return (
              <TableRow key={r.agent_name} data-testid={`trial-row-${r.agent_name}`}>
                <TableCell className="align-top">
                  {r.agent_name}
                  {simulated && (
                    <Badge variant="outline" data-testid={`trial-simulated-pill-${r.agent_name}`} className="ml-2 text-[10px] px-1.5 py-0">
                      <FormattedMessage id="team_creation.trial.mode_simulated_pill" />
                    </Badge>
                  )}
                </TableCell>
                <TableCell className="align-top">
                  {/* R-11/R-13: a 'simulated' row is VISUALLY DISTINCT — an amber
                      warning chip, NOT the green 'Đạt' pass — so a mock can never
                      be mistaken for a real pass (and it never opens the publish
                      gate). Real pass = green 'default'; warning = secondary;
                      fail/error = destructive (red). */}
                  {simulated ? (
                    <Badge
                      variant="outline"
                      data-testid={`trial-status-simulated-${r.agent_name}`}
                      className="border-status-warn-border bg-status-warn-bg/40 text-status-warn-text"
                    >
                      <AlertTriangle className="h-3 w-3 mr-1" aria-hidden="true" />
                      {trialStatusLabel('simulated', intl)}
                    </Badge>
                  ) : skipped ? (
                    /* spec trial-sample-grounding R-4: this agent never ran, because a step it
                       depends on produced no result. NEUTRAL on purpose — it is not a pass
                       (nothing was verified) and not a failure of its own (it was not given a
                       chance), so neither the green nor the red badge would be honest. The
                       destructive fallback below would have painted it red. */
                    <Badge
                      variant="outline"
                      data-testid={`trial-status-skipped-${r.agent_name}`}
                      className="border-line-soft bg-muted text-muted-foreground"
                    >
                      <MinusCircle className="h-3 w-3 mr-1" aria-hidden="true" />
                      {trialStatusLabel('skipped', intl)}
                    </Badge>
                  ) : (
                    <Badge variant={r.status === 'pass' ? 'default' : r.status === 'warning' ? 'secondary' : 'destructive'}>{trialStatusLabel(r.status, intl)}</Badge>
                  )}
                </TableCell>
                <TableCell className="align-top">
                  {formatTrialDuration(r.duration_ms, intl)}
                  {/* R-12 (OQ-3): a "chạy đồng thời" chip when this agent shared a
                      frontier batch with ≥1 other — the preview reflects the REAL
                      parallelism of `_run_frontier`, not a misleading topo-line. */}
                  {trialBatchByName.get(r.agent_name)?.concurrent && (
                    <Badge
                      variant="outline"
                      data-testid={`trial-concurrent-${r.agent_name}`}
                      data-batch={trialBatchByName.get(r.agent_name)?.batch}
                      className="ml-2 text-[10px] px-1.5 py-0"
                    >
                      <FormattedMessage id="team_creation.trial.concurrent" defaultMessage="Chạy đồng thời" />
                    </Badge>
                  )}
                </TableCell>
                <TrialResultOutputCell
                  r={r}
                  agents={agents}
                  onOpenSpec={onOpenSpec}
                  onBindSession={onBindSession}
                />
              </TableRow>
              );
            })}
          </TableBody>
        </Table>
        </div>
      )}
    </>
  );
}
