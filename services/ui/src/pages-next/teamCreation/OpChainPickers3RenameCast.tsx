import { useId, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Plus, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { ColumnCombobox } from './OpRowParts';
import { INPUT_CLS, PickerLabel } from './opChainUi';
import type { PickerProps } from './pickerShared';

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

export function RenamePicker({
  index,
  op,
  columns,
  onPatch,
  onUploadHint,
}: PickerProps) {
  const intl = useIntl();
  const params = op.params as Record<string, unknown>;
  const map = asRecord(params.map);
  const entries = Object.entries(map);
  const [oldDraft, setOldDraft] = useState('');
  const [newDraft, setNewDraft] = useState('');

  const setNew = (oldKey: string, newValue: string) => {
    onPatch({
      ...params,
      map: Object.fromEntries(entries.map(([key, value]) => (
        key === oldKey ? [key, newValue] : [key, value]
      ))),
    });
  };
  const removeEntry = (oldKey: string) => {
    onPatch({
      ...params,
      map: Object.fromEntries(entries.filter(([key]) => key !== oldKey)),
    });
  };
  const addEntry = () => {
    const oldKey = oldDraft.trim();
    if (!oldKey || oldKey in map) return;
    onPatch({ ...params, map: { ...map, [oldKey]: newDraft.trim() } });
    setOldDraft('');
    setNewDraft('');
  };

  return (
    <div className="space-y-2">
      <ul className="space-y-1 list-none" data-testid={`op-rename-${index}`}>
        {entries.length === 0 && (
          <li className="text-[11px] text-muted-foreground" data-testid={`op-rename-empty-${index}`}>
            <FormattedMessage
              id="team_creation.intake.rename.empty"
              defaultMessage="Chưa có đổi tên nào."
            />
          </li>
        )}
        {entries.map(([oldKey, newValue], entryIndex) => (
          <li key={oldKey} className="flex items-end gap-2">
            <label className="flex flex-col gap-1">
              <PickerLabel id="team_creation.intake.rename.old" defaultMessage="Cột gốc" />
              <span
                className="h-8 inline-flex items-center text-xs text-ink min-w-[120px] truncate"
                data-testid={`op-rename-old-${index}-${entryIndex}`}
              >
                {oldKey}
              </span>
            </label>
            <span className="pb-2 text-muted-foreground" aria-hidden="true">→</span>
            <label className="flex flex-col gap-1">
              <PickerLabel id="team_creation.intake.rename.new" defaultMessage="Tên mới" />
              <input
                className={INPUT_CLS}
                data-testid={`op-rename-new-${index}-${entryIndex}`}
                value={typeof newValue === 'string'
                  ? newValue
                  : String(newValue ?? '')}
                onChange={(event) => setNew(oldKey, event.target.value)}
              />
            </label>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="h-8 w-7 p-0 text-muted-foreground hover:text-status-err-text"
              onClick={() => removeEntry(oldKey)}
              data-testid={`op-rename-remove-${index}-${entryIndex}`}
              aria-label={intl.formatMessage({
                id: 'team_creation.intake.rename.remove',
                defaultMessage: 'Xóa đổi tên',
              })}
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </li>
        ))}
      </ul>
      <div className="flex items-end gap-2">
        <ColumnCombobox
          labelId="team_creation.intake.rename.old"
          labelDefault={intl.formatMessage({
            id: 'team_creation.intake.rename.old',
            defaultMessage: 'Cột gốc',
          })}
          testid={`op-rename-add-old-${index}`}
          value={oldDraft}
          suggestions={columns.filter((column) => !(column in map))}
          onUploadHint={onUploadHint}
          onChange={(value) => setOldDraft(value)}
        />
        <span className="pb-2 text-muted-foreground" aria-hidden="true">→</span>
        <label className="flex flex-col gap-1">
          <PickerLabel id="team_creation.intake.rename.new" defaultMessage="Tên mới" />
          <input
            className={INPUT_CLS}
            data-testid={`op-rename-add-new-${index}`}
            value={newDraft}
            onChange={(event) => setNewDraft(event.target.value)}
          />
        </label>
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="h-8 text-xs"
          onClick={addEntry}
          disabled={!oldDraft.trim()}
          data-testid={`op-rename-add-btn-${index}`}
        >
          <Plus className="mr-1 h-3 w-3" aria-hidden="true" />
          <FormattedMessage id="team_creation.intake.rename.add" defaultMessage="Thêm đổi tên" />
        </Button>
      </div>
    </div>
  );
}

const CAST_TYPE_HINTS = [
  'string', 'int', 'float', 'decimal(18,2)', 'date', 'datetime', 'bool',
];

export function CastPicker({
  index,
  op,
  columns,
  onPatch,
  onUploadHint,
}: PickerProps) {
  const intl = useIntl();
  const params = op.params as Record<string, unknown>;
  const field = typeof params.field === 'string' ? params.field : '';
  const toType = typeof params.to_type === 'string' ? params.to_type : '';
  const format = typeof params.format === 'string' ? params.format : '';
  const typeListId = useId();

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-3">
        <ColumnCombobox
          labelId="team_creation.intake.cast.field"
          labelDefault={intl.formatMessage({
            id: 'team_creation.intake.cast.field',
            defaultMessage: 'Cột cần ép kiểu',
          })}
          testid={`op-cast-field-${index}`}
          value={field}
          suggestions={columns}
          onUploadHint={onUploadHint}
          onChange={(value) => onPatch({ ...params, field: value })}
        />
        <label className="flex flex-col gap-1">
          <PickerLabel
            id="team_creation.intake.cast.toType"
            defaultMessage="Kiểu đích (to_type)"
          />
          <input
            className={INPUT_CLS}
            data-testid={`op-cast-to-type-${index}`}
            list={typeListId}
            value={toType}
            placeholder="decimal(18,2)"
            autoComplete="off"
            onChange={(event) => onPatch({ ...params, to_type: event.target.value })}
          />
          <datalist id={typeListId}>
            {CAST_TYPE_HINTS.map((type) => <option key={type} value={type} />)}
          </datalist>
        </label>
        <label className="flex flex-col gap-1">
          <PickerLabel
            id="team_creation.intake.cast.format"
            defaultMessage="Định dạng ngày (cho kiểu ngày)"
          />
          <input
            className={INPUT_CLS}
            style={{ maxWidth: '10rem' }}
            data-testid={`op-cast-format-${index}`}
            value={format}
            placeholder="%d/%m/%Y"
            onChange={(event) => onPatch({ ...params, format: event.target.value })}
          />
        </label>
      </div>
    </div>
  );
}
