import { useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Plus, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ColumnCombobox } from './OpRowParts';
import { INPUT_CLS, PickerLabel, SELECT_CLS } from './opChainUi';
import { asStringList, type PickerProps } from './pickerShared';

const ON_MISSING_OPTS: { v: string; id: string; defaultMessage: string }[] = [
  { v: 'fail', id: 'team_creation.intake.merge.onMissing.fail', defaultMessage: 'Báo lỗi' },
  { v: 'warn', id: 'team_creation.intake.merge.onMissing.warn', defaultMessage: 'Cảnh báo' },
  { v: 'ignore', id: 'team_creation.intake.merge.onMissing.ignore', defaultMessage: 'Bỏ qua' },
];

const MERGE_DEDUPE_OPTS: { v: string; id: string; defaultMessage: string }[] = [
  { v: 'none', id: 'team_creation.intake.dedupe.none', defaultMessage: 'Không khử trùng' },
  { v: 'keep_first', id: 'team_creation.intake.dedupe.keepFirst', defaultMessage: 'Giữ bản đầu' },
  { v: 'keep_last', id: 'team_creation.intake.dedupe.keepLast', defaultMessage: 'Giữ bản cuối' },
];

const UNION_SOURCE_KEY_MESSAGE = {
  id: 'team_creation.intake.union.sourceKey',
  defaultMessage: 'Cột khóa từ nguồn {n}',
} as const;

export function MergePicker({
  index,
  op,
  columns,
  onPatch,
  onUploadHint,
}: PickerProps) {
  const params = op.params as Record<string, unknown>;
  const expected = typeof params.expected_parts === 'number'
    ? String(params.expected_parts)
    : '';
  const onMissing = typeof params.on_missing_part === 'string'
    ? params.on_missing_part
    : 'fail';
  const dedupeKey = asStringList(params.dedupe_key);
  const dedupeStrategy = typeof params.dedupe_strategy === 'string'
    ? params.dedupe_strategy
    : 'none';
  const [keyDraft, setKeyDraft] = useState('');

  const setExpected = (value: string) => {
    const next = { ...params };
    const numeric = Number(value);
    if (value.trim() === '' || !Number.isFinite(numeric)) {
      delete next.expected_parts;
    } else {
      next.expected_parts = Math.trunc(numeric);
    }
    onPatch(next);
  };
  const addKey = (column: string) => {
    const nextColumn = column.trim();
    if (!nextColumn || dedupeKey.includes(nextColumn)) return;
    onPatch({ ...params, dedupe_key: [...dedupeKey, nextColumn] });
  };
  const removeKey = (column: string) => {
    onPatch({
      ...params,
      dedupe_key: dedupeKey.filter((key) => key !== column),
    });
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1">
          <PickerLabel
            id="team_creation.intake.merge.expectedParts"
            defaultMessage="Số phần kỳ vọng (expected_parts)"
          />
          <input
            className={INPUT_CLS}
            style={{ maxWidth: '8rem' }}
            inputMode="numeric"
            data-testid={`op-merge-expected-${index}`}
            value={expected}
            placeholder="—"
            onChange={(event) => setExpected(event.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1">
          <PickerLabel id="team_creation.intake.merge.onMissing" defaultMessage="Khi thiếu phần" />
          <select
            className={SELECT_CLS}
            data-testid={`op-merge-on-missing-${index}`}
            value={onMissing}
            onChange={(event) => onPatch({
              ...params,
              on_missing_part: event.target.value,
            })}
          >
            {ON_MISSING_OPTS.map((option) => (
              <option key={option.v} value={option.v}>
                <FormattedMessage id={option.id} defaultMessage={option.defaultMessage} />
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="flex flex-col gap-1">
        <PickerLabel
          id="team_creation.intake.merge.dedupeKey"
          defaultMessage="Khử trùng theo cột (dedupe_key)"
        />
        <div className="flex flex-col gap-1.5" data-testid={`op-merge-dedupe-key-${index}`}>
          {dedupeKey.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {dedupeKey.map((column) => (
                <Badge
                  key={column}
                  variant="outline"
                  className="text-[10px] px-1.5 py-0 gap-1"
                  data-testid={`op-merge-dedupe-key-${index}-${column}`}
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
              testid={`op-merge-dedupe-key-add-${index}`}
              value={keyDraft}
              suggestions={columns.filter((column) => !dedupeKey.includes(column))}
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
              data-testid={`op-merge-dedupe-key-add-btn-${index}`}
              aria-label="add-dedupe-key"
            >
              <Plus className="h-3 w-3" aria-hidden="true" />
            </Button>
          </div>
        </div>
      </div>

      {dedupeKey.length > 0 && (
        <label className="flex flex-col gap-1">
          <PickerLabel
            id="team_creation.intake.merge.dedupeStrategy"
            defaultMessage="Cách khử trùng"
          />
          <select
            className={SELECT_CLS}
            style={{ maxWidth: '12rem' }}
            data-testid={`op-merge-dedupe-strategy-${index}`}
            value={dedupeStrategy}
            onChange={(event) => onPatch({
              ...params,
              dedupe_strategy: event.target.value,
            })}
          >
            {MERGE_DEDUPE_OPTS.map((option) => (
              <option key={option.v} value={option.v}>
                <FormattedMessage id={option.id} defaultMessage={option.defaultMessage} />
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );
}

export function UnionPicker({
  index,
  op,
  columns,
  onPatch,
  onUploadHint,
}: PickerProps) {
  const intl = useIntl();
  const params = op.params as Record<string, unknown>;
  const unionColumns = asStringList(params.union_columns);
  const asName = typeof params.as === 'string' ? params.as : '';
  const rowCount = Math.max(2, unionColumns.length);

  const setColumn = (columnIndex: number, column: string) => {
    const next = Array.from(
      { length: rowCount },
      (_, index) => unionColumns[index] ?? '',
    );
    next[columnIndex] = column;
    onPatch({ ...params, union_columns: next });
  };
  const setAs = (value: string) => {
    const next = { ...params };
    if (value.trim() === '') delete next.as;
    else next.as = value;
    onPatch(next);
  };

  return (
    <div className="space-y-2" data-testid={`op-union-${index}`}>
      <p className="text-[11px] text-muted-foreground">
        <FormattedMessage
          id="team_creation.intake.union.help"
          defaultMessage="Chọn cột khóa từ MỖI nguồn để gộp thành một danh sách khóa đối soát duy nhất."
        />
      </p>
      <div className="flex flex-col gap-2" data-testid={`op-union-cols-${index}`}>
        {Array.from({ length: rowCount }, (_, columnIndex) => (
          <ColumnCombobox
            key={columnIndex}
            labelId={UNION_SOURCE_KEY_MESSAGE.id}
            labelDefault={UNION_SOURCE_KEY_MESSAGE.defaultMessage}
            labelValues={{ n: columnIndex + 1 }}
            testid={`op-union-col-${index}-${columnIndex}`}
            value={unionColumns[columnIndex] ?? ''}
            suggestions={columns}
            onUploadHint={onUploadHint}
            onChange={(value) => setColumn(columnIndex, value)}
          />
        ))}
      </div>
      <label className="flex flex-col gap-1">
        <PickerLabel
          id="team_creation.intake.union.as"
          defaultMessage="Tên cột kết quả (tuỳ chọn)"
        />
        <input
          className={INPUT_CLS}
          style={{ maxWidth: '16rem' }}
          data-testid={`op-union-as-${index}`}
          value={asName}
          placeholder={intl.formatMessage({
            id: 'team_creation.intake.union.asPlaceholder',
            defaultMessage: 'VD: Mã đối soát',
          })}
          onChange={(event) => setAs(event.target.value)}
        />
      </label>
    </div>
  );
}
