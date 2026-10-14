import { Link } from 'react-router-dom';
import { useIntl } from 'react-intl';
import { ArrowLeft } from 'lucide-react';
import { Card, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { STATUS_META } from '@/lib/runStatus';
import { formatAbsolute } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { AgentWorkResponse } from '@/types/agent-work';

interface Props {
  data: AgentWorkResponse | undefined;
  runId: string;
  onRerunWhole?: () => void;
  onCancel?: () => void;
  canRerun?: boolean;
  canCancel?: boolean;
}

/**
 * Top-of-page header for /runs/:id — surfaces the workflow display name, run
 * status pill, breadcrumb back to /runs, and the high-level actions.
 */
export function RunHeaderCard({ data, runId, onRerunWhole, onCancel, canRerun, canCancel }: Props) {
  const intl = useIntl();
  const status = data?.status ?? '';
  const meta = STATUS_META[status] ?? STATUS_META.cancelled;
  const wfName = data?.workflow?.display_name ?? data?.workflow?.id ?? runId;

  return (
    <Card>
      <CardContent className="pt-6 pb-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0 flex-1 space-y-1">
            <Link
              to="/runs"
              className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-ink"
            >
              <ArrowLeft className="h-3 w-3" aria-hidden="true" />
              {intl.formatMessage({ id: 'run.backToRuns', defaultMessage: 'Tất cả lượt chạy' })}
            </Link>
            <h1 className="text-2xl font-semibold text-ink truncate" data-testid="run-header-title">
              {wfName}
            </h1>
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <span
                className={cn(
                  'inline-block px-2.5 py-0.5 rounded-full text-xs font-semibold',
                  meta.cls,
                )}
                data-testid="run-status-pill"
              >
                {intl.formatMessage({ id: meta.labelKey })}
              </span>
              <span className="font-mono text-[11px]">{runId}</span>
              {data?.started_at && (
                <span>
                  {intl.formatMessage({ id: 'run.started', defaultMessage: 'Bắt đầu' })}: {formatAbsolute(data.started_at)}
                </span>
              )}
              {data?.finished_at && (
                <span>
                  {intl.formatMessage({ id: 'run.finished', defaultMessage: 'Kết thúc' })}: {formatAbsolute(data.finished_at)}
                </span>
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 shrink-0 sm:flex-nowrap">
            {canRerun && (
              <Button size="sm" variant="outline" onClick={onRerunWhole}>
                {intl.formatMessage({ id: 'run.action.rerunAll', defaultMessage: 'Chạy lại toàn bộ' })}
              </Button>
            )}
            {canCancel && (
              <Button size="sm" variant="destructive" onClick={onCancel}>
                {intl.formatMessage({ id: 'run.action.cancel', defaultMessage: 'Huỷ' })}
              </Button>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
