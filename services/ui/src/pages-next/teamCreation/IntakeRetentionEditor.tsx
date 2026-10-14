import { DatasetActivityConfig } from '@/components/builder/DatasetActivityConfig';
import { FormattedMessage } from 'react-intl';

interface RetentionConfig extends Record<string, unknown> {
  mode?: string;
  period?: string;
  natural_key?: string[];
  business_date_field?: string;
}

interface Props {
  retentions: RetentionConfig[];
  columns: string[];
  startIndex: number;
  onChange: (index: number, config: RetentionConfig) => void;
}

function changedConfig(
  current: RetentionConfig,
  next: Record<string, unknown>,
): RetentionConfig {
  const patch: RetentionConfig = {};
  for (const key of new Set([...Object.keys(current), ...Object.keys(next)])) {
    const before = current[key];
    const after = next[key];
    if (JSON.stringify(before) !== JSON.stringify(after)) patch[key] = after;
  }
  return patch;
}

export function IntakeRetentionEditor({ retentions, columns, startIndex, onChange }: Props) {
  if (retentions.length === 0) return null;

  return <section aria-labelledby="intake-activities-heading" className="space-y-3">
    <h4 id="intake-activities-heading" className="text-xs font-semibold uppercase text-muted-foreground">
      <FormattedMessage id="dataset_config.steps.title" defaultMessage="Các bước lưu và sử dụng dữ liệu" />
    </h4>
    <div className="space-y-3" data-testid="intake-retention-steps">
    {retentions.map((retention, index) => {
      const writes = retention.mode === 'write' || retention.mode === 'write_then_read';
      const reads = retention.mode === 'read' || retention.mode === 'write_then_read';
      const previousSteps = retentions.slice(0, index).reduce((count, item) => count
        + (item.mode === 'write' || item.mode === 'write_then_read' ? 1 : 0)
        + (item.mode === 'read' || item.mode === 'write_then_read' ? 1 : 0), 0);
      const writeStep = startIndex + previousSteps + 1;
      const readStep = writeStep + (writes ? 1 : 0);
      return <div key={index} className="space-y-3">
        {writes && <section className="space-y-3 rounded-lg border border-line-soft bg-paper p-3" data-testid={`retention-write-${index}`}>
          <h5 className="text-sm font-semibold">{writeStep}. <FormattedMessage id="dataset_config.write.title" defaultMessage="Lưu dữ liệu để dùng cho các lần sau" /></h5>
          <DatasetActivityConfig stepType="dataset_sink" config={retention}
            columns={columns} onChange={(next) => onChange(index, changedConfig(retention, next))} />
        </section>}
        {reads && <section className="space-y-3 rounded-lg border border-line-soft bg-paper p-3" data-testid={`retention-read-${index}`}>
          <h5 className="text-sm font-semibold">{readStep}. <FormattedMessage id="dataset_config.read.title" defaultMessage="Lấy dữ liệu đã lưu để tính lũy kế" /></h5>
          <DatasetActivityConfig stepType="dataset_source"
            config={{ dataset_ref: writes ? { mode: 'upstream', from_step: `dataset_sink_${index}` } : undefined, period: retention.period }}
            onChange={(next) => onChange(index, { period: typeof next.period === 'string' ? next.period : undefined,
              ...(writes ? {} : { dataset_id: (next.dataset_ref as { dataset_id?: string } | undefined)?.dataset_id }) })} />
        </section>}
      </div>;
    })}
    </div>
  </section>;
}
