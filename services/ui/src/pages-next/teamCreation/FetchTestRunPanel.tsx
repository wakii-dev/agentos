import { useEffect, useMemo, useState } from 'react';
import { FlaskConical, Loader2 } from 'lucide-react';
import { FormattedMessage, useIntl } from 'react-intl';
import { api } from '@/lib/api';
import type { IntakeDryRunResult, SourceSample } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { Button } from '@/components/ui/button';
import { DryRunResult } from './DryRunResult';
import type { IntakeSourceContract } from './IntakeOpChainContainerDerivations';
import { sourceSampleLabel, sourceSampleReady } from './sourceSampleReadiness';

export function FetchTestRunPanel({
  sessionId, contracts, sourceSamples, onBeforeRun,
}: {
  sessionId: string;
  contracts: IntakeSourceContract[];
  sourceSamples: Record<string, SourceSample>;
  onBeforeRun?: () => Promise<void>;
}) {
  const intl = useIntl();
  const sources = useMemo(() => [
    ...new Map(contracts.map((contract) => [contract.sourceName, contract])).values(),
  ], [contracts]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<IntakeDryRunResult | null>(null);
  const requiredReady = sources.every((source) =>
    sourceSampleReady(source, sourceSamples[source.sourceName]));
  const sampleRevision = JSON.stringify(sources.map((source) => sourceSamples[source.sourceName] ?? null));
  useEffect(() => { setResult(null); }, [sampleRevision]);

  const run = async () => {
    setRunning(true);
    setError(null);
    setResult(null);
    try {
      await onBeforeRun?.();
      const trial = await api.teamTrial(sessionId, 'real');
      setResult({
        ok: !trial.not_ready,
        issues: (trial.blocking ?? []).map((issue) => issue.message ?? issue.code ?? ''),
        overall_status: trial.overall_status,
        per_agent: (trial.results ?? []).map((row) => ({
          agent_id: row.agent_id ?? row.agent_name,
          name: row.agent_name,
          status: row.status,
          // Trial rows may omit mode (optional upstream); default to 'simulated'
          // rather than fabricate 'executed' when the trial did not report it.
          mode: row.mode ?? 'simulated',
          error: row.error_meta?.detail ?? undefined,
        })),
      });
    } catch (caught) {
      setError(formatApiError(caught, intl, 'team_creation.intake.dryRun.error'));
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="rounded-md border border-line-soft bg-paper-2/40 p-3 space-y-3" data-testid="fetch-test-run-panel">
      <div className="flex items-center gap-2">
        <FlaskConical className="h-4 w-4 text-accent" aria-hidden="true" />
        <h5 className="text-sm font-semibold text-ink">
          <FormattedMessage id="team_creation.intake.dryRun.title" defaultMessage="Chạy thử với mẫu" />
        </h5>
      </div>
      <p className="text-xs text-muted-foreground">
        <FormattedMessage
          id="team_creation.intake.fetchTest.hint"
          defaultMessage="Dữ liệu mẫu đã lưu tại từng nguồn được dùng để chạy thử. Nguồn lấy từ cổng dùng bản ghi thao tác đã dạy khi chạy thật."
        />
      </p>
      <ul className="space-y-1.5 list-none" data-testid="fetch-test-source-list">
        {sources.map((source) => {
          const ready = sourceSampleReady(source, sourceSamples[source.sourceName]);
          const label = source.inputMode === 'configured' && source.contentKind !== 'table'
            ? intl.formatMessage({ id: 'team_creation.intake.fetchTest.configured', defaultMessage: 'Nguồn này dùng cấu hình Fetch đã thiết lập.' })
            : ready ? sourceSampleLabel(sourceSamples[source.sourceName])
              : intl.formatMessage({ id: 'team_creation.intake.dryRun.missingSource', defaultMessage: 'Chưa có dữ liệu mẫu; tải lại tại nguồn này' });
          return <li key={source.sourceName} className="text-xs rounded border border-line-soft bg-surface-soft px-2 py-1" data-testid={`fetch-test-source-${source.sourceName}`}>
            <span className="font-medium">{source.sourceName}</span>
            <span className="text-muted-foreground"> — {label}</span>
          </li>;
        })}
      </ul>
      <Button
        type="button" size="sm" disabled={running || !requiredReady}
        data-testid="fetch-test-run" onClick={() => void run()}
      >
        {running && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" aria-hidden="true" />}
        <FormattedMessage id="team_creation.intake.dryRun.run" defaultMessage="Chạy thử với mẫu" />
      </Button>
      {error && <p role="alert" className="text-sm text-status-err-text">{error}</p>}
      {result && <DryRunResult result={result} />}
    </div>
  );
}
