import { useIntl } from 'react-intl';
import { X } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';

export interface FilterRule {
  column: string;
  match: string;
  values: string[];
  action: string;
}

const MATCH_OPTIONS = ['contains_all', 'contains_any', 'equals', 'starts_with', 'regex'] as const;
const ACTION_OPTIONS = ['exclude', 'include'] as const;

interface Props {
  rules: FilterRule[];
  onChange: (rules: FilterRule[]) => void;
}

export function FilterRulesTable({ rules, onChange }: Props) {
  const intl = useIntl();

  const update = (idx: number, patch: Partial<FilterRule>) => {
    const next = rules.map((r, i) => (i === idx ? { ...r, ...patch } : r));
    onChange(next);
  };

  const addRow = () => {
    onChange([...rules, { column: '', match: 'contains_any', values: [], action: 'exclude' }]);
  };

  const removeRow = (idx: number) => {
    onChange(rules.filter((_, i) => i !== idx));
  };

  return (
    <div className="space-y-2">
      <div className="overflow-x-auto -mx-1 px-1">
        <table className="w-full min-w-[480px] text-xs">
          <thead>
            <tr className="text-muted-foreground">
              <th className="text-left">{intl.formatMessage({ id: 'builder.config.column', defaultMessage: 'Column' })}</th>
              <th className="text-left">{intl.formatMessage({ id: 'builder.config.match', defaultMessage: 'Match' })}</th>
              <th className="text-left">{intl.formatMessage({ id: 'builder.config.values', defaultMessage: 'Values' })}</th>
              <th className="text-left">{intl.formatMessage({ id: 'builder.config.action', defaultMessage: 'Action' })}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {rules.map((rule, idx) => (
              <tr key={idx} className="border-t border-line-soft">
                <td className="py-1 pr-1">
                  <Input value={rule.column} onChange={(e) => update(idx, { column: e.target.value })} className="h-7 text-xs" />
                </td>
                <td className="py-1 pr-1">
                  <select
                    value={rule.match}
                    onChange={(e) => update(idx, { match: e.target.value })}
                    className="h-7 w-full rounded border border-line bg-paper px-1 text-xs"
                    aria-label={intl.formatMessage({ id: 'builder.config.match', defaultMessage: 'Match' })}
                  >
                    {MATCH_OPTIONS.map((o) => <option key={o} value={o}>{o}</option>)}
                  </select>
                </td>
                <td className="py-1 pr-1">
                  <Input
                    value={rule.values.join(', ')}
                    onChange={(e) => update(idx, { values: e.target.value.split(',').map((v) => v.trim()).filter(Boolean) })}
                    className="h-7 text-xs"
                  />
                </td>
                <td className="py-1 pr-1">
                  <select
                    value={rule.action}
                    onChange={(e) => update(idx, { action: e.target.value })}
                    className="h-7 w-full rounded border border-line bg-paper px-1 text-xs"
                    aria-label={intl.formatMessage({ id: 'builder.config.action', defaultMessage: 'Action' })}
                  >
                    {ACTION_OPTIONS.map((o) => <option key={o} value={o}>{o}</option>)}
                  </select>
                </td>
                <td className="py-1">
                  <Button variant="ghost" size="sm" className="h-7 px-1 text-status-err" onClick={() => removeRow(idx)} aria-label={intl.formatMessage({ id: 'common.delete', defaultMessage: 'Delete' })}><X className="h-4 w-4" /></Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Button variant="outline" size="sm" onClick={addRow} className="w-full">
        {intl.formatMessage({ id: 'builder.config.addRule', defaultMessage: '+ Add rule' })}
      </Button>
    </div>
  );
}
