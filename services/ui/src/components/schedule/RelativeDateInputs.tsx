// Relative-date inputs control (spec relative-date-inputs · RD-4).
//
// For each declared date input of a scheduled workflow, lets the user choose a
// FIXED date or a RELATIVE descriptor (unit D/W/M/Y + signed offset + optional
// start/end anchor) so a cron firing computes the date against its OWN run time.
// The descriptor is self-contained ({relative, format}) — the format travels from
// the recording capture (RD-3) so the resolved date is rendered as the portal
// expects. A live, SERVER-AUTHORITATIVE preview (api.previewScheduleDates, resolved
// against the cron's next-fire) shows what each firing will use — never drifting
// from the backend resolver.
import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { humanizeName } from '@/lib/utils';

export interface DateInputDecl {
  name: string;
  format?: string;
  description?: string;
}

export interface RelativeDescriptor {
  relative: string;
  format?: string;
}

export type DateUnit = 'D' | 'W' | 'M' | 'Y';
export type DateAnchor = '' | 'SOM' | 'EOM' | 'SOY' | 'EOY' | 'SOW' | 'EOW';

// ── Pure helpers (unit-tested) ───────────────────────────────────────────────

/** A value is a relative descriptor when it is an object carrying a non-empty
 *  `relative` string (mirrors the backend `is_relative_descriptor`). */
export function isRelativeDescriptor(v: unknown): v is RelativeDescriptor {
  return (
    typeof v === 'object' && v !== null &&
    typeof (v as { relative?: unknown }).relative === 'string' &&
    (v as { relative: string }).relative.trim().length > 0
  );
}

/** Compose a token from parts. Offset 0 stays explicit (`D0`) so it round-trips. */
export function composeRelative(unit: DateUnit, offset: number, anchor: DateAnchor): string {
  const off = Number.isFinite(offset) ? Math.trunc(offset) : 0;
  const base = `${unit}${off}`;
  return anchor ? `${base}:${anchor}` : base;
}

/** Parse a token back into parts (for editing). Invalid → defaults (D, 0, none). */
export function parseRelative(token: string): { unit: DateUnit; offset: number; anchor: DateAnchor } {
  const m = /^([DWMY])([+-]?\d+)?(?::(SOM|EOM|SOY|EOY|SOW|EOW))?$/.exec((token || '').trim());
  if (!m) return { unit: 'D', offset: 0, anchor: '' };
  return {
    unit: m[1] as DateUnit,
    offset: m[2] ? parseInt(m[2], 10) : 0,
    anchor: (m[3] as DateAnchor) || '',
  };
}

const UNITS: DateUnit[] = ['D', 'W', 'M', 'Y'];
const ANCHORS: DateAnchor[] = ['', 'SOM', 'EOM', 'SOY', 'EOY', 'SOW', 'EOW'];

// ── Component ────────────────────────────────────────────────────────────────

interface Props {
  workflowId: string;
  cron: string;
  timezone: string;
  dateInputs: DateInputDecl[];
  /** Current default_inputs (literal strings and/or relative descriptors). */
  value: Record<string, unknown>;
  onChange: (next: Record<string, unknown>) => void;
}

export function RelativeDateInputs({ workflowId, cron, timezone, dateInputs, value, onChange }: Props) {
  const intl = useIntl();

  // Server-authoritative preview: resolve the relative descriptors against the
  // cron's next-fire. Keyed on the descriptor set + cron + tz so it refreshes as the
  // user edits. Only fires when at least one input is relative (else nothing to show).
  const hasRelative = useMemo(
    () => dateInputs.some((d) => isRelativeDescriptor(value[d.name])),
    [dateInputs, value],
  );
  const previewKey = JSON.stringify({ v: value, cron, timezone });
  const previewQuery = useQuery({
    queryKey: ['schedule-preview', workflowId, previewKey],
    queryFn: () => api.previewScheduleDates(workflowId, { default_inputs: value, cron_expression: cron, timezone }),
    enabled: !!workflowId && hasRelative,
    staleTime: 10_000,
  });
  const resolved = previewQuery.data?.resolved ?? {};

  const setInput = (name: string, next: unknown) => onChange({ ...value, [name]: next });

  const setMode = (d: DateInputDecl, mode: 'fixed' | 'relative') => {
    if (mode === 'relative') {
      setInput(d.name, { relative: 'D-1', format: d.format } as RelativeDescriptor);
    } else {
      setInput(d.name, ''); // fixed → empty literal for the user to fill
    }
  };

  const updateRel = (d: DateInputDecl, parts: Partial<{ unit: DateUnit; offset: number; anchor: DateAnchor }>) => {
    const cur = parseRelative(isRelativeDescriptor(value[d.name]) ? (value[d.name] as RelativeDescriptor).relative : 'D-1');
    const merged = { ...cur, ...parts };
    setInput(d.name, { relative: composeRelative(merged.unit, merged.offset, merged.anchor), format: d.format } as RelativeDescriptor);
  };

  // Preset "last month": set the first two date inputs to M-1:SOM / M-1:EOM.
  const applyLastMonthPreset = () => {
    if (dateInputs.length === 0) return;
    const next = { ...value };
    next[dateInputs[0].name] = { relative: 'M-1:SOM', format: dateInputs[0].format } as RelativeDescriptor;
    if (dateInputs[1]) next[dateInputs[1].name] = { relative: 'M-1:EOM', format: dateInputs[1].format } as RelativeDescriptor;
    onChange(next);
  };

  if (dateInputs.length === 0) return null;

  return (
    <div className="space-y-3" data-testid="relative-date-inputs">
      <div className="flex items-center justify-between">
        <Label className="text-sm font-medium">{intl.formatMessage({ id: 'schedule.relDate.title' })}</Label>
        {dateInputs.length >= 1 && (
          <Button type="button" size="sm" variant="outline" onClick={applyLastMonthPreset}>
            {intl.formatMessage({ id: 'schedule.relDate.presetLastMonth' })}
          </Button>
        )}
      </div>

      {dateInputs.map((d) => {
        const v = value[d.name];
        const rel = isRelativeDescriptor(v);
        const parts = parseRelative(rel ? (v as RelativeDescriptor).relative : 'D-1');
        const label = d.description?.trim() || humanizeName(d.name);
        return (
          <div key={d.name} className="rounded-md border border-line-soft p-3 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-medium text-ink">{label}</span>
              <Select value={rel ? 'relative' : 'fixed'} onValueChange={(m) => setMode(d, m as 'fixed' | 'relative')}>
                <SelectTrigger className="w-36" aria-label={intl.formatMessage({ id: 'schedule.relDate.mode' })}>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="fixed">{intl.formatMessage({ id: 'schedule.relDate.fixed' })}</SelectItem>
                  <SelectItem value="relative">{intl.formatMessage({ id: 'schedule.relDate.relative' })}</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {rel ? (
              <div className="flex flex-wrap items-end gap-2">
                <div className="space-y-1">
                  <Label htmlFor={`unit-${d.name}`} className="text-xs text-muted-foreground">
                    {intl.formatMessage({ id: 'schedule.relDate.unit' })}
                  </Label>
                  <Select value={parts.unit} onValueChange={(u) => updateRel(d, { unit: u as DateUnit })}>
                    <SelectTrigger id={`unit-${d.name}`} className="w-28">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {UNITS.map((u) => (
                        <SelectItem key={u} value={u}>{intl.formatMessage({ id: `schedule.relDate.unit.${u}` })}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor={`offset-${d.name}`} className="text-xs text-muted-foreground">
                    {intl.formatMessage({ id: 'schedule.relDate.offset' })}
                  </Label>
                  <Input
                    id={`offset-${d.name}`}
                    type="number"
                    className="w-24"
                    value={String(parts.offset)}
                    onChange={(e) => updateRel(d, { offset: parseInt(e.target.value, 10) || 0 })}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor={`anchor-${d.name}`} className="text-xs text-muted-foreground">
                    {intl.formatMessage({ id: 'schedule.relDate.anchor' })}
                  </Label>
                  <Select value={parts.anchor || 'none'} onValueChange={(a) => updateRel(d, { anchor: (a === 'none' ? '' : a) as DateAnchor })}>
                    <SelectTrigger id={`anchor-${d.name}`} className="w-40">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">{intl.formatMessage({ id: 'schedule.relDate.anchor.none' })}</SelectItem>
                      {ANCHORS.filter((a) => a).map((a) => (
                        <SelectItem key={a} value={a}>{intl.formatMessage({ id: `schedule.relDate.anchor.${a}` })}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              </div>
            ) : (
              <Input
                aria-label={label}
                placeholder={d.format || 'dd/MM/yyyy'}
                value={typeof v === 'string' ? v : ''}
                onChange={(e) => setInput(d.name, e.target.value)}
              />
            )}

            {rel && (
              <p className="text-xs text-muted-foreground" data-testid={`preview-${d.name}`}>
                {intl.formatMessage({ id: 'schedule.relDate.preview' })}:{' '}
                <span className="font-mono text-ink">{resolved[d.name] ?? '…'}</span>
                {' · '}<span className="font-mono">{(v as RelativeDescriptor).relative}</span>
              </p>
            )}
          </div>
        );
      })}
      {previewQuery.data?.next_fire && (
        <p className="text-xs text-muted-foreground">
          {intl.formatMessage({ id: 'schedule.relDate.nextFire' })}:{' '}
          <span className="font-mono">{new Date(previewQuery.data.next_fire).toLocaleString()}</span>
        </p>
      )}
    </div>
  );
}
