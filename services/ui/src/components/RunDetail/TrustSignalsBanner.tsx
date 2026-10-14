import { useIntl } from 'react-intl';
import { Card, CardContent } from '@/components/ui/card';
import { formatDuration } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { TrustSignals } from '@/types/agent-work';

interface Props {
  trust: TrustSignals | null | undefined;
  visible: boolean;
}

/**
 * Sticky 4-card banner shown when a run is awaiting approval. Surfaces the
 * "trust signals" the PO asked for so an approver can decide quickly:
 *   (a) Số liệu tóm tắt — input/output rows, errors, amount at risk
 *   (b) Agents đã verify — verified_by list
 *   (c) Input → Output diff
 *   (d) Lịch sử rerun
 */
export function TrustSignalsBanner({ trust, visible }: Props) {
  const intl = useIntl();
  if (!visible || !trust) return null;

  const summary = trust.summary ?? {};
  const verified = trust.verified_by ?? [];
  const rerunHistory = (trust.rerun_history ?? []).filter((r) => r.rerun_count > 0);
  const inputRows = summary.input_rows ?? null;
  const outputRows = summary.output_rows ?? null;
  const errors = summary.errors ?? null;
  const amount = summary.amount_at_risk ?? null;

  return (
    <section
      className="sticky top-0 z-20 bg-status-warn-bg/40 border border-status-warn rounded-lg p-3 mb-3"
      role="region"
      aria-label={intl.formatMessage({ id: 'run.trust.region', defaultMessage: 'Tín hiệu duyệt' })}
      data-testid="trust-signals-banner"
    >
      <p className="text-xs font-semibold text-status-warn uppercase tracking-wide mb-2">
        {intl.formatMessage({ id: 'run.trust.title', defaultMessage: 'Cần duyệt — 4 tín hiệu để quyết nhanh' })}
      </p>
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
        <TrustCard
          title={intl.formatMessage({ id: 'run.trust.summary', defaultMessage: 'Số liệu tóm tắt' })}
        >
          <KV k="Input" v={inputRows == null ? '—' : intl.formatMessage({ id: 'runDetail.trust.rows' }, { count: inputRows.toLocaleString('vi-VN') })} />
          <KV k="Output" v={outputRows == null ? '—' : intl.formatMessage({ id: 'runDetail.trust.rows' }, { count: outputRows.toLocaleString('vi-VN') })} />
          <KV
            k={intl.formatMessage({ id: 'runDetail.trust.errorLabel' })}
            v={errors == null ? '—' : String(errors)}
            tone={errors && errors > 0 ? 'err' : undefined}
          />
          <KV
            k={intl.formatMessage({ id: 'runDetail.trust.amountAtRisk' })}
            v={amount == null ? '—' : `${amount.toLocaleString('vi-VN')} ₫`}
          />
        </TrustCard>

        <TrustCard
          title={intl.formatMessage({ id: 'run.trust.verified_by', defaultMessage: 'Agents đã verify' })}
        >
          {verified.length === 0 ? (
            <p className="text-xs text-muted-foreground">{intl.formatMessage({ id: 'run.trust.noVerified', defaultMessage: 'Chưa có agent nào hoàn thành.' })}</p>
          ) : (
            <ul className="space-y-1 text-xs">
              {verified.slice(0, 4).map((v) => (
                <li key={v.agent_id} className="flex items-baseline justify-between gap-2">
                  <span className="font-medium text-ink">{v.display_name}</span>
                  <span className="text-muted-foreground">{formatDuration(v.duration_ms || undefined)}</span>
                </li>
              ))}
            </ul>
          )}
        </TrustCard>

        <TrustCard
          title={intl.formatMessage({ id: 'run.trust.diff', defaultMessage: 'Input → Output' })}
        >
          {inputRows == null && outputRows == null ? (
            <p className="text-xs text-muted-foreground">{intl.formatMessage({ id: 'run.trust.noDiff', defaultMessage: 'Chưa có dữ liệu so sánh.' })}</p>
          ) : (
            <p className="text-sm font-mono">
              {(inputRows ?? 0).toLocaleString('vi-VN')} → {(outputRows ?? 0).toLocaleString('vi-VN')}{' '}
              <span className={cn('text-xs', errors && errors > 0 ? 'text-status-err' : 'text-muted-foreground')}>
                ({intl.formatMessage({ id: 'runDetail.trust.errors' }, { count: errors ?? 0 })})
              </span>
            </p>
          )}
        </TrustCard>

        <TrustCard
          title={intl.formatMessage({ id: 'run.trust.rerun_history', defaultMessage: 'Lịch sử rerun' })}
        >
          {rerunHistory.length === 0 ? (
            <p className="text-xs text-muted-foreground">{intl.formatMessage({ id: 'run.trust.noRerun', defaultMessage: 'Không có lần chạy lại nào.' })}</p>
          ) : (
            <ul className="space-y-1 text-xs">
              {rerunHistory.slice(0, 4).map((r, i) => (
                <li key={i}>
                  <span className="font-mono">{r.task_id ?? '—'}</span>{' '}
                  <span className="text-status-warn font-semibold">{intl.formatMessage({ id: 'runDetail.trust.rerunCount' }, { count: r.rerun_count })}</span>
                </li>
              ))}
            </ul>
          )}
        </TrustCard>
      </div>
    </section>
  );
}

function TrustCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card className="bg-paper">
      <CardContent className="pt-3 pb-3">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground mb-2">
          {title}
        </p>
        <div className="space-y-1">{children}</div>
      </CardContent>
    </Card>
  );
}

function KV({ k, v, tone }: { k: string; v: string; tone?: 'err' }) {
  return (
    <div className="flex items-baseline justify-between gap-2 text-xs">
      <span className="text-muted-foreground">{k}</span>
      <span className={cn('font-medium', tone === 'err' ? 'text-status-err' : 'text-ink')}>{v}</span>
    </div>
  );
}
