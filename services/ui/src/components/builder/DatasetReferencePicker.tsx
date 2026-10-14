import { useQuery } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { api, type DatasetCatalogItem } from '@/lib/api';
import { qk } from '@/lib/queryKeys';

export type DatasetReference =
  | { mode: 'upstream'; from_step: string }
  | { mode: 'catalog'; dataset_id: string };

export interface UpstreamDatasetStep { id: string; label: string }

interface Props {
  value?: DatasetReference;
  upstreamSteps?: UpstreamDatasetStep[];
  onChange: (value: DatasetReference) => void;
}

export function DatasetReferencePicker({ value, upstreamSteps = [], onChange }: Props) {
  const intl = useIntl();
  const mode = value?.mode ?? (upstreamSteps.length ? 'upstream' : 'catalog');
  const catalog = useQuery({
    queryKey: qk.datasetCatalog(),
    queryFn: () => api.listDatasetCatalog(),
    enabled: mode === 'catalog',
  });
  const datasets = catalog.data?.datasets ?? [];
  const selectedDatasetId = value?.mode === 'catalog' ? value.dataset_id : undefined;
  const selected = mode === 'catalog'
    ? datasets.find((item) => item.dataset_id === selectedDatasetId)
    : undefined;

  const chooseMode = (next: 'upstream' | 'catalog') => {
    if (next === 'upstream') onChange({ mode: 'upstream', from_step: upstreamSteps[0]?.id ?? '' });
    else onChange({ mode: 'catalog', dataset_id: datasets[0]?.dataset_id ?? '' });
  };

  return (
    <div className="space-y-2" data-testid="dataset-reference-picker">
      <select
        aria-label={intl.formatMessage({ id: 'builder.datasetRef.mode' })}
        className="h-9 w-full rounded border border-line bg-paper px-2 text-sm"
        value={mode}
        onChange={(event) => chooseMode(event.target.value as 'upstream' | 'catalog')}
      >
        <option value="upstream">{intl.formatMessage({ id: 'builder.datasetRef.upstream' })}</option>
        <option value="catalog">{intl.formatMessage({ id: 'builder.datasetRef.catalog' })}</option>
      </select>

      {mode === 'upstream' ? (
        <select
          aria-label={intl.formatMessage({ id: 'builder.datasetRef.upstreamStep' })}
          className="h-9 w-full rounded border border-line bg-paper px-2 text-sm"
          value={value?.mode === 'upstream' ? value.from_step : ''}
          onChange={(event) => onChange({ mode: 'upstream', from_step: event.target.value })}
        >
          <option value="">{intl.formatMessage({ id: 'builder.config.selectOption' })}</option>
          {upstreamSteps.map((step) => <option key={step.id} value={step.id}>{step.label}</option>)}
        </select>
      ) : (
        <CatalogSelect
          datasets={datasets}
          value={value?.mode === 'catalog' ? value.dataset_id : ''}
          loading={catalog.isLoading}
          failed={catalog.isError}
          onChange={(dataset_id) => onChange({ mode: 'catalog', dataset_id })}
        />
      )}

      {selected && (
        <p className="text-[11px] text-muted-foreground" data-testid="dataset-columns">
          {intl.formatMessage({ id: 'builder.datasetRef.columns' })}: {selected.columns_raw.join(', ') || '—'}
        </p>
      )}
    </div>
  );
}

function CatalogSelect({ datasets, value, loading, failed, onChange }: {
  datasets: DatasetCatalogItem[]; value: string; loading: boolean; failed: boolean;
  onChange: (datasetId: string) => void;
}) {
  const intl = useIntl();
  if (loading) return <p className="text-xs text-muted-foreground">{intl.formatMessage({ id: 'common.loading' })}</p>;
  if (failed) return <p className="text-xs text-status-err">{intl.formatMessage({ id: 'builder.datasetRef.loadFailed' })}</p>;
  return (
    <select
      aria-label={intl.formatMessage({ id: 'builder.datasetRef.dataset' })}
      className="h-9 w-full rounded border border-line bg-paper px-2 text-sm"
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      <option value="">{intl.formatMessage({ id: 'builder.datasetRef.selectDataset' })}</option>
      {datasets.map((item) => (
        <option key={item.dataset_id} value={item.dataset_id}>
          {item.portal} — {item.columns_raw.join(', ') || intl.formatMessage({ id: 'builder.datasetRef.noColumns' })}
        </option>
      ))}
    </select>
  );
}
