import { useIntl } from 'react-intl';
import { ChevronDown, ChevronUp, Plus, Trash2 } from 'lucide-react';
import type { IntakeTransform } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { slugifyVi } from '@/lib/slug';

type FieldType = 'string' | 'number' | 'integer' | 'boolean' | 'date';
interface ExtractField { name: string; label: string; type: FieldType; instruction: string }
interface Props {
  index: number;
  op: IntakeTransform;
  onPatch: (params: Record<string, unknown>) => void;
}

const TYPES: FieldType[] = ['string', 'number', 'integer', 'boolean', 'date'];

const TYPE_MESSAGE_IDS: Record<FieldType, string> = {
  string: 'team_creation.extract.type.text',
  number: 'team_creation.extract.type.decimal',
  integer: 'team_creation.extract.type.integer',
  boolean: 'team_creation.extract.type.yesNo',
  date: 'team_creation.extract.type.date',
};

function fieldsOf(op: IntakeTransform): ExtractField[] {
  if (!Array.isArray(op.params?.fields)) return [];
  return op.params.fields.map((raw) => {
    const value = raw && typeof raw === 'object' ? raw as Record<string, unknown> : {};
    const type = TYPES.includes(value.type as FieldType) ? value.type as FieldType : 'string';
    return {
      name: typeof value.name === 'string' ? value.name : '',
      label: typeof value.label === 'string'
        ? value.label
        : typeof value.name === 'string' ? value.name : '',
      type,
      instruction: typeof value.instruction === 'string' ? value.instruction : '',
    };
  });
}

export function ExtractFieldsPicker({ index, op, onPatch }: Props) {
  const intl = useIntl();
  const fields = fieldsOf(op);
  const apply = (next: ExtractField[]) => onPatch({ ...op.params, fields: next });
  const patch = (i: number, value: Partial<ExtractField>) =>
    apply(fields.map((field, n) => n === i ? { ...field, ...value } : field));
  const move = (from: number, to: number) => {
    if (to < 0 || to >= fields.length) return;
    const next = [...fields];
    const [field] = next.splice(from, 1);
    next.splice(to, 0, field);
    apply(next);
  };

  return (
    <div className="space-y-2" data-testid={`extract-fields-${index}`}>
      {fields.map((field, i) => (
        <div key={i} className="grid gap-2 rounded-md border border-line-soft p-2 md:grid-cols-[1fr_9rem_2fr_auto]">
          <Input
            value={field.label}
            onChange={(event) => {
              const label = event.target.value;
              patch(i, { label, name: slugifyVi(label, `field_${i + 1}`) });
            }}
            placeholder={intl.formatMessage({ id: 'team_creation.extract.fieldName', defaultMessage: 'Tên trường' })}
            aria-label={intl.formatMessage({ id: 'team_creation.extract.fieldName', defaultMessage: 'Tên trường' })}
          />
          <select
            value={field.type}
            onChange={(event) => patch(i, { type: event.target.value as FieldType })}
            className="h-9 rounded-md border border-line-soft bg-paper px-2 text-sm text-ink"
            aria-label={intl.formatMessage({ id: 'team_creation.extract.fieldType', defaultMessage: 'Kiểu dữ liệu' })}
          >
            {TYPES.map((type) => (
              <option key={type} value={type}>{intl.formatMessage({ id: TYPE_MESSAGE_IDS[type] })}</option>
            ))}
          </select>
          <Input
            value={field.instruction}
            onChange={(event) => patch(i, { instruction: event.target.value })}
            placeholder={intl.formatMessage({ id: 'team_creation.extract.instruction', defaultMessage: 'Hướng dẫn cách trích' })}
            aria-label={intl.formatMessage({ id: 'team_creation.extract.instruction', defaultMessage: 'Hướng dẫn cách trích' })}
          />
          <div className="flex items-center">
            <Button type="button" variant="ghost" size="icon" onClick={() => move(i, i - 1)} disabled={i === 0} aria-label={intl.formatMessage({ id: 'team_creation.extract.moveUp' })}><ChevronUp className="h-4 w-4" /></Button>
            <Button type="button" variant="ghost" size="icon" onClick={() => move(i, i + 1)} disabled={i === fields.length - 1} aria-label={intl.formatMessage({ id: 'team_creation.extract.moveDown' })}><ChevronDown className="h-4 w-4" /></Button>
            <Button type="button" variant="ghost" size="icon" onClick={() => apply(fields.filter((_, n) => n !== i))} aria-label={intl.formatMessage({ id: 'team_creation.extract.removeField' })}><Trash2 className="h-4 w-4" /></Button>
          </div>
        </div>
      ))}
      <Button type="button" variant="outline" size="sm" onClick={() => apply([...fields, { name: `field_${fields.length + 1}`, label: '', type: 'string', instruction: '' }])}>
        <Plus className="mr-1 h-4 w-4" />
        {intl.formatMessage({ id: 'team_creation.extract.addField', defaultMessage: 'Thêm trường' })}
      </Button>
    </div>
  );
}
