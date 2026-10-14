// ── Live trial progress table (Package 3A.3) ────────────────────────────────
// Moved VERBATIM out of TeamCreation.tsx (whitespace-only re-indent). Fed by the
// page's SSE per-agent progress map so rows render one-by-one BEFORE POST /trial
// resolves; replaced by the authoritative results table once results arrive.
import { FormattedMessage, useIntl } from 'react-intl';
import { Loader2 } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Table, TableHeader, TableBody, TableHead, TableRow, TableCell } from '@/components/ui/table';
import { trialStatusLabel } from './trialFormat';
import type { TrialLiveRow } from './useTrialOrchestration';

export interface TrialLiveProgressProps {
  showLiveTrial: boolean;
  liveTrialRows: TrialLiveRow[];
}

export function TrialLiveProgress({ showLiveTrial, liveTrialRows }: TrialLiveProgressProps) {
  const intl = useIntl();
  return (
    <>
      {/* W2 T-2.1: live trial table fed by SSE per-agent progress. Renders
          row-by-row as each agent flips status, BEFORE POST /trial resolves
          (AC-4.3 — bảng render dần từng agent). Replaced by the final results
          table the moment trialResults arrive. */}
      {showLiveTrial && (
        <div className="overflow-x-auto" data-testid="trial-live-progress">
          <p className="mt-4 text-xs text-muted-foreground inline-flex items-center gap-1.5" aria-live="polite">
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            <FormattedMessage id="team_creation.trial.running" defaultMessage="Đang chạy thử từng tác nhân…" />
          </p>
          <Table className="mt-2">
            <TableHeader>
              <TableRow>
                <TableHead><FormattedMessage id="team_creation.trial.agent" /></TableHead>
                <TableHead><FormattedMessage id="team_creation.trial.status" /></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {liveTrialRows.map((r) => (
                <TableRow key={r.id} data-testid={`trial-live-row-${r.id}`}>
                  <TableCell className="align-top">{r.name}</TableCell>
                  <TableCell className="align-top">
                    <Badge variant={r.status === 'pass' ? 'default' : r.status === 'warning' ? 'secondary' : r.status === 'fail' || r.status === 'error' ? 'destructive' : 'outline'}>
                      {r.status === 'running' || !r.status ? (
                        <span className="inline-flex items-center gap-1">
                          <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                          <FormattedMessage id="team_creation.trial.status_running" defaultMessage="Đang chạy" />
                        </span>
                      ) : (
                        trialStatusLabel(r.status ?? '', intl)
                      )}
                    </Badge>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </>
  );
}
