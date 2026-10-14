import { useState } from 'react';
import { FormattedMessage } from 'react-intl';
import { Plus, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ColumnCombobox } from './OpRowParts';
import { PickerLabel, SELECT_CLS } from './opChainUi';
import { asStringList, type PickerProps } from './pickerShared';

const DEDUPE_STRATEGY_OPTS: { v: string; id: string; defaultMessage: string }[] = [
  { v: 'keep_first', id: 'team_creation.intake.dedupe.keepFirst', defaultMessage: 'Giữ bản đầu' },
  { v: 'keep_last', id: 'team_creation.intake.dedupe.keepLast', defaultMessage: 'Giữ bản cuối' },
];

export function DedupePicker({
  index,
  op,
  columns,
  onPatch,
  onUploadHint,
}: PickerProps) {
  const params = op.params as Record<string, unknown>;
  const key = asStringList(params.key);
  const strategy = typeof params.strategy === 'string'
    ? params.strategy
    : 'keep_first';
  const [keyDraft, setKeyDraft] = useState('');

  const addKey = (column: string) => {
    const nextColumn = column.trim();
    if (!nextColumn || key.includes(nextColumn)) return;
    onPatch({ ...params, key: [...key, nextColumn] });
  };
  const removeKey = (column: string) => {
    onPatch({ ...params, key: key.filter((item) => item !== column) });
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-col gap-1">
        <PickerLabel
          id="team_creation.intake.dedupe.key"
          defaultMessage="Khử trùng theo cột"
        />
        <div className="flex flex-col gap-1.5" data-testid={`op-dedupe-key-${index}`}>
          {key.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {key.map((column) => (
                <Badge
                  key={column}
                  variant="outline"
                  className="text-[10px] px-1.5 py-0 gap-1"
                  data-testid={`op-dedupe-key-${index}-${column}`}
                >
                  {column}
                  <button
                    type="button"
                    onClick={() => removeKey(column)}
                    aria-label="remove-dedupe-key"
                    className="hover:text-status-err-text"
                  >
                    <Trash2 className="h-2.5 w-2.5" aria-hidden="true" />
                  </button>
                </Badge>
              ))}
            </div>
          )}
          <div className="flex items-end gap-2">
            <ColumnCombobox
              testid={`op-dedupe-key-add-${index}`}
              value={keyDraft}
              suggestions={columns.filter((column) => !key.includes(column))}
              onUploadHint={onUploadHint}
              onChange={(value) => setKeyDraft(value)}
            />
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="h-8 text-xs"
              onClick={() => {
                addKey(keyDraft);
                setKeyDraft('');
              }}
              disabled={!keyDraft.trim()}
              data-testid={`op-dedupe-key-add-btn-${index}`}
              aria-label="add-dedupe-key"
            >
              <Plus className="h-3 w-3" aria-hidden="true" />
            </Button>
          </div>
        </div>
      </div>
      <label className="flex flex-col gap-1">
        <PickerLabel
          id="team_creation.intake.dedupe.strategy"
          defaultMessage="Giữ bản ghi nào"
        />
        <select
          className={SELECT_CLS}
          style={{ maxWidth: '12rem' }}
          data-testid={`op-dedupe-strategy-${index}`}
          value={strategy}
          onChange={(event) => onPatch({
            ...params,
            strategy: event.target.value,
          })}
        >
          {DEDUPE_STRATEGY_OPTS.map((option) => (
            <option key={option.v} value={option.v}>
              <FormattedMessage id={option.id} defaultMessage={option.defaultMessage} />
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
