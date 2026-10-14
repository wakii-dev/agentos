// spec excel-multi-sheet-selection R-9 / T-13: an xlsx deliverable that fills a sheet of an
// input workbook (built from intake `output.template`). The user can change the target sheet
// or switch back to exporting a new file. Presentational — patches flow up via onChange.
import { FormattedMessage, useIntl } from 'react-intl';
import { Button } from '@/components/ui/button';
import { INPUT_CLS } from './opChainUi';

export interface DeliverableTemplate {
  input: string;
  sheet: string;
  sheet_pattern?: string;
}

export function isDeliverableTemplate(value: unknown): value is DeliverableTemplate {
  if (!value || typeof value !== 'object') return false;
  const record = value as Record<string, unknown>;
  return typeof record.input === 'string' && typeof record.sheet === 'string';
}

export function ReportTemplateTarget({
  index, at, template, onChange,
}: {
  index: number;
  at: number;
  template: DeliverableTemplate;
  onChange: (template: DeliverableTemplate | null) => void;
}) {
  const intl = useIntl();
  return (
    <div
      className="flex flex-wrap items-center gap-2 text-xs text-ink sm:col-span-4"
      data-testid={`op-report-template-${index}-${at}`}
    >
      <span>
        <FormattedMessage
          id="team_creation.report.template.label"
          defaultMessage="Ghi vào sheet của tệp đầu vào {input}"
          values={{
            // react-intl splices rich-text values into a child ARRAY — an element without
            // a key triggers React's unique-key warning on every render.
            input: <code key="input" className="rounded bg-surface-soft px-1">{template.input}</code>,
          }}
        />
      </span>
      <input
        className={INPUT_CLS}
        value={template.sheet}
        aria-label={intl.formatMessage({
          id: 'team_creation.report.template.sheet',
          defaultMessage: 'Sheet đích',
        })}
        data-testid={`op-report-template-sheet-${index}-${at}`}
        onChange={(event) => onChange({ ...template, sheet: event.target.value })}
      />
      <Button
        type="button"
        size="sm"
        variant="ghost"
        onClick={() => onChange(null)}
        data-testid={`op-report-template-remove-${index}-${at}`}
      >
        <FormattedMessage
          id="team_creation.report.template.remove"
          defaultMessage="Xuất tệp mới thay vì ghi vào sheet"
        />
      </Button>
    </div>
  );
}
