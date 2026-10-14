// spec excel-multi-sheet-selection R-3 / OQ-2: the "Cần bạn xác nhận" row for a workbook
// SOURCE whose sheet is not bound. The user ticks one or more sheets; a sheet whose name
// carries a period number can also accept the proposed pattern so next period's renamed sheet
// still binds. Presentational — the staged pick flows up through onResolveSheets.
import { useId } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import type { Unresolved } from '@/lib/api';
import { chosenSheets, sourceAt } from './UnresolvedPanelModel';

interface UnresolvedSheetChoiceProps {
  unresolved: Unresolved;
  intake: Record<string, unknown> | null;
  busy: boolean;
  onResolveSheets: (
    unresolved: Unresolved,
    sheets: string[],
    patterns: Record<string, string>,
  ) => void;
}

export function UnresolvedSheetChoice({
  unresolved,
  intake,
  busy,
  onResolveSheets,
}: UnresolvedSheetChoiceProps) {
  const intl = useIntl();
  const legendId = useId();
  const source = sourceAt(intake, unresolved.source_index ?? -1);
  const chosen = chosenSheets(source);
  const patterns = source.sheet_patterns && typeof source.sheet_patterns === 'object'
    ? source.sheet_patterns as Record<string, string>
    : {};
  const suggestions = unresolved.pattern_suggestions ?? {};

  const emit = (sheets: string[], nextPatterns: Record<string, string>) => {
    const kept = Object.fromEntries(
      Object.entries(nextPatterns).filter(([sheet]) => sheets.includes(sheet)),
    );
    onResolveSheets(unresolved, sheets, kept);
  };
  const toggleSheet = (sheet: string, checked: boolean) => {
    const next = checked
      ? unresolved.options.filter((option) => option === sheet || chosen.includes(option))
      : chosen.filter((value) => value !== sheet);
    emit(next, patterns);
  };
  const togglePattern = (sheet: string, checked: boolean) => {
    const next = { ...patterns };
    if (checked && suggestions[sheet]) next[sheet] = suggestions[sheet];
    else delete next[sheet];
    emit(chosen, next);
  };

  return (
    <fieldset
      className="space-y-1.5"
      data-testid={`unresolved-sheets-${unresolved.step_id}`}
      disabled={busy}
    >
      <legend id={legendId} className="text-[10px] uppercase tracking-wide text-muted-foreground">
        <FormattedMessage
          id="team_creation.intake.unresolved.sheetChoice.label"
          defaultMessage="Sheet cần dùng"
        />
      </legend>
      {unresolved.options.map((sheet) => {
        const checked = chosen.includes(sheet);
        const suggestion = suggestions[sheet];
        return (
          <div key={sheet} className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <label className="flex items-center gap-1.5 text-sm text-ink">
              <input
                type="checkbox"
                checked={checked}
                onChange={(event) => toggleSheet(sheet, event.target.checked)}
                data-testid={`unresolved-sheet-${unresolved.step_id}-${sheet}`}
              />
              <span>{sheet}</span>
            </label>
            {checked && suggestion && (
              <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <input
                  type="checkbox"
                  checked={patterns[sheet] === suggestion}
                  onChange={(event) => togglePattern(sheet, event.target.checked)}
                  data-testid={`unresolved-sheet-pattern-${unresolved.step_id}-${sheet}`}
                  aria-label={intl.formatMessage(
                    {
                      id: 'team_creation.intake.unresolved.sheetChoice.patternAria',
                      defaultMessage: 'Dùng mẫu tên {pattern} cho sheet {sheet}',
                    },
                    { pattern: suggestion, sheet },
                  )}
                />
                <FormattedMessage
                  id="team_creation.intake.unresolved.sheetChoice.pattern"
                  defaultMessage="Tên đổi theo kỳ — nhận cả sheet dạng “{pattern}”"
                  values={{ pattern: suggestion }}
                />
              </label>
            )}
          </div>
        );
      })}
    </fieldset>
  );
}
