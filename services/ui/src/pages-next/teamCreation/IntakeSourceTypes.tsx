import { FormattedMessage, type IntlShape } from 'react-intl';
import { Loader2 } from 'lucide-react';
import { SOURCES } from './FetchSourcePicker';
import { kindToSourceId, type IntakeSource } from './IntakePanelHelpers';

/** Source-kind choices in the shared intake assessment. */
export function IntakeSourceTypes({
  sources, intl, savingSourceKind, onChange,
}: {
  sources: IntakeSource[];
  intl: IntlShape;
  savingSourceKind: number | null;
  onChange: (index: number, sourceId: string) => Promise<void>;
}) {
  if (!sources.some((source) => source?.role !== 'output')) return null;
  return (
    <section data-testid="intake-source-types" className="mb-3">
      <h4 className="mb-1.5 text-xs font-semibold uppercase text-muted-foreground">
        <FormattedMessage id="team_creation.intake.source_types.title" defaultMessage="Loại nguồn dữ liệu" />
      </h4>
      <ul className="space-y-1.5">
        {sources.map((source, index) => source?.role === 'output' ? null : (
          <li key={index} data-testid={`intake-source-type-${index}`}
            className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-medium text-ink">
              {String(source?.name ?? intl.formatMessage({
                id: 'team_creation.intake.sourceN', defaultMessage: 'Nguồn {n}',
              }, { n: index + 1 }))}
            </span>
            <select data-testid={`intake-source-type-select-${index}`}
              className="h-7 rounded-md border border-line-soft bg-paper px-2 pr-6 text-xs text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
              value={kindToSourceId(source)} disabled={savingSourceKind !== null}
              onChange={(event) => { void onChange(index, event.target.value); }}>
              {SOURCES.map((option) => <option key={option.id} value={option.id}>
                {intl.formatMessage(option.label)}
              </option>)}
            </select>
            {savingSourceKind === index && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" aria-hidden="true" />}
          </li>
        ))}
      </ul>
    </section>
  );
}
