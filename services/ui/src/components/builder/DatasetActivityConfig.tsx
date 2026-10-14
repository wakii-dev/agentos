import { useId } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { ChevronDown } from 'lucide-react';
import { DatasetReferencePicker, type DatasetReference, type UpstreamDatasetStep } from './DatasetReferencePicker';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';

interface Props {
  stepType: 'dataset_sink' | 'dataset_source';
  config: Record<string, unknown>;
  columns?: string[];
  upstreamDatasetSteps?: UpstreamDatasetStep[];
  onChange: (config: Record<string, unknown>) => void;
}

const PERIODS = ['today', 'week_prev', 'wtd', 'mtd', 'month_prev', 'ytd'] as const;
export const DATE_FORMATS = [
  { value: 'yyyy-MM-dd', label: 'YYYY-MM-DD' },
  { value: 'yyyy/MM/dd', label: 'YYYY/MM/DD' },
  { value: 'yyyy.MM.dd', label: 'YYYY.MM.DD' },
  { value: 'dd/MM/yyyy', label: 'DD/MM/YYYY' },
  { value: 'dd-MM-yyyy', label: 'DD-MM-YYYY' },
  { value: 'dd.MM.yyyy', label: 'DD.MM.YYYY' },
  { value: 'MM/dd/yyyy', label: 'MM/DD/YYYY' },
  { value: 'MM-dd-yyyy', label: 'MM-DD-YYYY' },
  { value: 'MM.dd.yyyy', label: 'MM.DD.YYYY' },
  { value: 'd/M/yyyy', label: 'D/M/YYYY' },
  { value: 'M/d/yyyy', label: 'M/D/YYYY' },
  { value: 'yyyyMMdd', label: 'YYYYMMDD' },
  { value: 'ddMMyyyy', label: 'DDMMYYYY' },
  { value: 'yyyy-MM-dd HH:mm', label: 'YYYY-MM-DD HH:mm' },
  { value: 'yyyy-MM-dd HH:mm:ss', label: 'YYYY-MM-DD HH:mm:ss' },
  { value: 'yyyy/MM/dd HH:mm', label: 'YYYY/MM/DD HH:mm' },
  { value: 'yyyy/MM/dd HH:mm:ss', label: 'YYYY/MM/DD HH:mm:ss' },
  { value: 'dd/MM/yyyy HH:mm', label: 'DD/MM/YYYY HH:mm' },
  { value: 'dd/MM/yyyy HH:mm:ss', label: 'DD/MM/YYYY HH:mm:ss' },
  { value: 'dd-MM-yyyy HH:mm', label: 'DD-MM-YYYY HH:mm' },
  { value: 'dd-MM-yyyy HH:mm:ss', label: 'DD-MM-YYYY HH:mm:ss' },
  { value: 'MM/dd/yyyy HH:mm', label: 'MM/DD/YYYY HH:mm' },
  { value: 'MM/dd/yyyy HH:mm:ss', label: 'MM/DD/YYYY HH:mm:ss' },
  { value: 'yyyy-MM-ddTHH:mm', label: 'YYYY-MM-DDTHH:mm (ISO)' },
  { value: 'yyyy-MM-ddTHH:mm:ss', label: 'YYYY-MM-DDTHH:mm:ss (ISO)' },
] as const;

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

function ColumnMultiSelect({ columns, selected, label, description, testId, onChange }: {
  columns: string[]; selected: string[]; label: React.ReactNode; description: React.ReactNode;
  testId: string; onChange: (columns: string[]) => void;
}) {
  const intl = useIntl();
  return <div className="space-y-1.5" data-testid={testId}>
    <p className="text-sm font-medium text-ink">{label}</p>
    <p className="text-xs text-muted-foreground">{description}</p>
    {columns.length === 0 ? <p className="text-xs text-status-warn-text">
      <FormattedMessage id="dataset_config.columns.empty" defaultMessage="Hãy tải tệp dữ liệu mẫu ở bước đầu để chọn cột." />
    </p> : <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="outline" className="w-full justify-between font-normal" aria-label={intl.formatMessage({
          id: 'dataset_config.columns.open', defaultMessage: 'Chọn cột',
        })}>
          <span className="truncate" title={selected.join(', ')}>{selected.length > 0
            ? intl.formatMessage({ id: 'dataset_config.columns.selected', defaultMessage: 'Đã chọn {count} cột: {columns}' }, {
              count: selected.length, columns: selected.join(', '),
            })
            : intl.formatMessage({ id: 'dataset_config.columns.placeholder', defaultMessage: 'Chọn một hoặc nhiều cột' })}</span>
          <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent className="max-h-64 min-w-[var(--radix-dropdown-menu-trigger-width)] overflow-y-auto">
        {columns.map((column) => <DropdownMenuCheckboxItem key={column} checked={selected.includes(column)}
          onSelect={(event) => event.preventDefault()}
          onCheckedChange={(checked) => onChange(checked
            ? [...selected, column]
            : selected.filter((item) => item !== column))}>
          {column}
        </DropdownMenuCheckboxItem>)}
      </DropdownMenuContent>
    </DropdownMenu>}
  </div>;
}

function DatasetSinkFields({ config, columns = [], onChange }: Omit<Props, 'stepType' | 'upstreamDatasetSteps'>) {
  const dateSourceName = useId();
  const coverageModeName = useId();
  const naturalKey = stringList(config.natural_key);
  const piiColumns = stringList((config.pii_policy as { columns?: unknown } | undefined)?.columns);
  const dateField = typeof config.business_date_field === 'string' ? config.business_date_field : '';
  const usesBatchDate = config.business_date_param === 'as_of_date';
  const dateMode = config.business_date_mode === 'field' || dateField ? 'field'
    : config.business_date_mode === 'batch' || usesBatchDate ? 'batch' : '';
  const coverageMode = typeof config.coverage_mode === 'string' ? config.coverage_mode : '';
  const patch = (next: Record<string, unknown>) => onChange({ ...config, ...next });

  return <div className="space-y-4" data-testid="dataset-sink-config">
    <ColumnMultiSelect columns={columns} selected={naturalKey} testId="dataset-natural-key"
      label={<><FormattedMessage id="dataset_config.identity.label" defaultMessage="Cột nhận biết cùng một bản ghi" /> *</>}
      description={<FormattedMessage id="dataset_config.identity.help" defaultMessage="Chọn một hoặc nhiều cột giúp nhận ra cùng một bản ghi khi dữ liệu được lấy lại ở lần sau." />}
      onChange={(value) => patch({ natural_key: value })} />

    <fieldset className="space-y-2">
      <legend className="text-sm font-medium text-ink">
        <FormattedMessage id="dataset_config.has_date.label" defaultMessage="Dữ liệu mẫu có cột ngày không?" /> *
      </legend>
      <div className="flex flex-wrap gap-4">
        <label className="flex items-center gap-2 text-sm"><input type="radio" name={dateSourceName}
          checked={dateMode === 'field'} onChange={() => patch({ business_date_mode: 'field', business_date_param: undefined })} />
          <FormattedMessage id="dataset_config.answer.yes" defaultMessage="Có" /></label>
        <label className="flex items-center gap-2 text-sm"><input type="radio" name={dateSourceName}
          checked={dateMode === 'batch'} onChange={() => patch({ business_date_mode: 'batch', business_date_field: undefined, date_format: undefined, business_date_param: 'as_of_date' })} />
          <FormattedMessage id="dataset_config.answer.no" defaultMessage="Không" /></label>
      </div>
    </fieldset>

    <fieldset className="space-y-2" data-testid="dataset-coverage-mode">
      <legend className="text-sm font-medium text-ink">
        <FormattedMessage id="dataset_config.coverage.label" defaultMessage="Portal xác định khoảng ngày xuất dữ liệu như thế nào?" /> *
      </legend>
      <p className="text-xs text-muted-foreground">
        <FormattedMessage id="dataset_config.coverage.help" defaultMessage="Chọn đúng với thao tác đã dạy. Hệ thống sẽ dừng nếu cấu hình và bản ghi không khớp." />
      </p>
      <div className="space-y-2">
        <label className="flex items-start gap-2 text-sm"><input type="radio" name={coverageModeName}
          checked={coverageMode === 'run_input_range'} onChange={() => patch({ coverage_mode: 'run_input_range' })} />
          <span><FormattedMessage id="dataset_config.coverage.run_input" defaultMessage="Người chạy chọn Từ ngày – Đến ngày trên portal" /></span>
        </label>
        <label className="flex items-start gap-2 text-sm"><input type="radio" name={coverageModeName}
          checked={coverageMode === 'previous_day'} onChange={() => patch({ coverage_mode: 'previous_day' })} />
          <span><FormattedMessage id="dataset_config.coverage.previous_day" defaultMessage="Portal tự xuất dữ liệu ngày hôm trước (D-1), không nhập ngày" /></span>
        </label>
      </div>
    </fieldset>

    {dateMode === 'field' && <div className="grid gap-3 sm:grid-cols-2" data-testid="dataset-date-fields">
      <label className="space-y-1 text-sm font-medium text-ink">
        <FormattedMessage id="dataset_config.date_field.label" defaultMessage="Cột ngày dùng để tính lũy kế" /> *
        <select value={dateField} onChange={(event) => patch({ business_date_field: event.target.value || undefined })}
          className="mt-1 h-9 w-full rounded border border-line bg-paper px-2 text-sm">
          <option value=""><FormattedMessage id="dataset_config.date_field.placeholder" defaultMessage="Chọn cột ngày" /></option>
          {columns.map((column) => <option key={column} value={column}>{column}</option>)}
        </select>
      </label>
      <label className="space-y-1 text-sm font-medium text-ink">
        <FormattedMessage id="dataset_config.date_format.label" defaultMessage="Kiểu dữ liệu ngày" /> *
        <select value={typeof config.date_format === 'string' ? config.date_format : ''}
          onChange={(event) => patch({ date_format: event.target.value || undefined })}
          className="mt-1 h-9 w-full rounded border border-line bg-paper px-2 text-sm">
          <option value=""><FormattedMessage id="dataset_config.date_format.placeholder" defaultMessage="Chọn kiểu dữ liệu ngày" /></option>
          {DATE_FORMATS.map((option) => <option key={option.label} value={option.value}>{option.label}</option>)}
        </select>
      </label>
    </div>}
    {dateMode === 'batch' && <p className="rounded-md bg-paper-2 p-3 text-sm text-muted-foreground" data-testid="dataset-batch-date-help">
      <FormattedMessage id="dataset_config.batch_date.help" defaultMessage="Với file một ngày, hệ thống dùng ngày trong receipt đã fetch làm ngày nghiệp vụ." />
    </p>}

    <label className="block space-y-1 text-sm font-medium text-ink">
      <FormattedMessage id="dataset_config.duplicate.label" defaultMessage="Nếu có nhiều bản ghi giống nhau trong một lần lấy dữ liệu" /> *
      <select value={typeof config.dedupe_in_batch === 'string' ? config.dedupe_in_batch : 'fail'}
        onChange={(event) => patch({ dedupe_in_batch: event.target.value })}
        className="mt-1 h-9 w-full rounded border border-line bg-paper px-2 text-sm">
        <option value="keep_first"><FormattedMessage id="dataset_config.duplicate.first" defaultMessage="Giữ bản xuất hiện trước" /></option>
        <option value="keep_last"><FormattedMessage id="dataset_config.duplicate.last" defaultMessage="Giữ bản xuất hiện sau" /></option>
        <option value="fail"><FormattedMessage id="dataset_config.duplicate.fail" defaultMessage="Dừng và báo lỗi để kiểm tra" /></option>
      </select>
    </label>

    <ColumnMultiSelect columns={columns} selected={piiColumns} testId="dataset-pii-columns"
      label={<FormattedMessage id="dataset_config.pii.label" defaultMessage="Cột chứa dữ liệu cá nhân" />}
      description={<FormattedMessage id="dataset_config.pii.help" defaultMessage="Có thể chọn nhiều cột để hệ thống áp dụng quy tắc bảo vệ và kiểm soát truy cập phù hợp." />}
      onChange={(value) => patch({ pii_policy: value.length > 0 ? { columns: value } : undefined })} />
  </div>;
}

function DatasetSourceFields({ config, upstreamDatasetSteps, onChange }: Omit<Props, 'stepType' | 'columns'>) {
  const intl = useIntl();
  const reference = config.dataset_ref as DatasetReference | undefined;
  const upstream = reference?.mode === 'upstream';
  return <div className="space-y-4" data-testid="dataset-source-config">
    {upstream ? <div className="rounded-md bg-paper-2 p-3">
      <p className="text-sm font-medium text-ink"><FormattedMessage id="dataset_config.read_source.upstream" defaultMessage="Dữ liệu đã lưu ở bước trước" /></p>
      <p className="text-xs text-muted-foreground"><FormattedMessage id="dataset_config.read_source.upstream_help" defaultMessage="Bước này tự động đọc cả dữ liệu vừa được lưu." /></p>
    </div> : <DatasetReferencePicker value={reference} upstreamSteps={upstreamDatasetSteps}
      onChange={(next) => onChange({ ...config, dataset_ref: next })} />}
    <label className="block space-y-1 text-sm font-medium text-ink">
      <FormattedMessage id="dataset_config.period.label" defaultMessage="Giai đoạn cần tính" /> *
      <select value={typeof config.period === 'string' ? config.period : ''}
        onChange={(event) => onChange({ ...config, period: event.target.value })}
        className="mt-1 h-9 w-full rounded border border-line bg-paper px-2 text-sm">
        <option value=""><FormattedMessage id="builder.config.selectOption" defaultMessage="Chọn giai đoạn" /></option>
        {PERIODS.map((period) => <option key={period} value={period}>
          {intl.formatMessage({ id: `builder.datasetPeriod.${period}` })}
        </option>)}
      </select>
    </label>
  </div>;
}

export function DatasetActivityConfig(props: Props) {
  return props.stepType === 'dataset_sink'
    ? <DatasetSinkFields config={props.config} columns={props.columns} onChange={props.onChange} />
    : <DatasetSourceFields config={props.config} upstreamDatasetSteps={props.upstreamDatasetSteps} onChange={props.onChange} />;
}
