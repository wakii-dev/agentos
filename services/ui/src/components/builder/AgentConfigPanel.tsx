import { useState } from 'react';
import { useIntl, FormattedMessage } from 'react-intl';
import { useQuery, useMutation } from '@tanstack/react-query';
import { api } from '@/lib/api';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Button } from '@/components/ui/button';
import { Sparkles } from 'lucide-react';
import { toast } from 'sonner';
import { FilterRulesTable, type FilterRule } from './FilterRulesTable';
import type { UpstreamDatasetStep } from './DatasetReferencePicker';
import { DatasetActivityConfig } from './DatasetActivityConfig';

interface Props {
  stepType: string;
  config: Record<string, unknown>;
  onChange: (config: Record<string, unknown>) => void;
  sampleMetadata?: Record<string, unknown>;
  sampleRows?: unknown[];
  upstreamDatasetSteps?: UpstreamDatasetStep[];
  columnOptions?: string[];
}

function titleCase(s: string) {
  return s.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

function isFilterRuleShape(items: unknown): boolean {
  if (!items || typeof items !== 'object') return false;
  const props = (items as Record<string, unknown>).properties;
  if (!props || typeof props !== 'object') return false;
  const keys = Object.keys(props as object);
  return ['column', 'match', 'values', 'action'].every((k) => keys.includes(k));
}

export function AgentConfigPanel({ stepType, config, onChange, sampleMetadata, sampleRows, upstreamDatasetSteps, columnOptions = [] }: Props) {
  const intl = useIntl();
  const [aiSuggestedFields, setAiSuggestedFields] = useState<Set<string>>(new Set());
  const { data: schema, isLoading } = useQuery({
    queryKey: ['agent-type-schema', stepType],
    queryFn: () => api.getAgentTypeConfigSchema(stepType),
    enabled: !!stepType,
  });

  const suggestMutation = useMutation({
    mutationFn: () => api.aiSuggestConfig({ step_type: stepType, sample_metadata: sampleMetadata || {}, sample_rows: sampleRows }),
    onSuccess: (res) => {
      onChange({ ...config, ...res.config_patch });
      setAiSuggestedFields(new Set(Object.keys(res.config_patch)));
      toast.success(res.explanation);
    },
    onError: (e: Error) => toast.error(intl.formatMessage({ id: 'builder.suggest.failed', defaultMessage: 'Suggest failed: {error}' }, { error: e.message })),
  });

  if (isLoading) return <p className="text-xs text-muted-foreground">{intl.formatMessage({ id: 'common.loading', defaultMessage: 'Loading...' })}</p>;
  if (!schema?.properties) return null;

  if (stepType === 'dataset_sink' || stepType === 'dataset_source') {
    return <DatasetActivityConfig stepType={stepType} config={config} onChange={onChange}
      columns={columnOptions} upstreamDatasetSteps={upstreamDatasetSteps} />;
  }

  const properties = schema.properties as Record<string, Record<string, unknown>>;
  const required = (schema.required as string[]) || [];

  const handleChange = (key: string, value: unknown) => {
    onChange({ ...config, [key]: value });
  };

  return (
    <div className="space-y-3" data-testid="agent-config-panel">
      <Button size="sm" variant="outline" onClick={() => suggestMutation.mutate()} disabled={suggestMutation.isPending} aria-label={intl.formatMessage({ id: 'builder.suggest.button', defaultMessage: 'Gợi ý config' })}>
        <Sparkles className="h-3.5 w-3.5 mr-1.5" aria-hidden="true" />
        <FormattedMessage id="builder.suggest.button" defaultMessage="Gợi ý config" />
      </Button>
      {Object.entries(properties).map(([key, prop]) => {
        const type = (Array.isArray(prop.type) ? prop.type.find((item) => item !== 'null') : prop.type) as string;
        const label = titleCase(key);
        const description = prop.description as string | undefined;
        const isRequired = required.includes(key);

        return (
          <div key={key} className="space-y-1">
            <Label htmlFor={`cfg-${key}`}>
              {aiSuggestedFields.has(key) && <Sparkles className="inline h-3 w-3 mr-1 text-accent-emphasis" aria-hidden="true" />}
              {label}{isRequired && ' *'}
            </Label>
            {description && <p className="text-[11px] text-muted-foreground">{description}</p>}
            {renderField(key, prop, type)}
          </div>
        );
      })}
    </div>
  );

  function renderField(key: string, prop: Record<string, unknown>, type: string) {
    const value = config[key];

    // string + enum → select
    if (type === 'string' && Array.isArray(prop.enum)) {
      return (
        <select
          id={`cfg-${key}`}
          value={(value as string) ?? ''}
          onChange={(e) => handleChange(key, e.target.value)}
          className="h-9 w-full rounded border border-line bg-paper px-2 text-sm"
          aria-label={titleCase(key)}
        >
          <option value="">{intl.formatMessage({ id: 'builder.config.selectOption', defaultMessage: '-- Select --' })}</option>
          {(prop.enum as string[]).map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      );
    }

    // string (plain or uri)
    if (type === 'string') {
      return (
        <Input
          id={`cfg-${key}`}
          type={prop.format === 'uri' ? 'url' : 'text'}
          value={(value as string) ?? ''}
          onChange={(e) => handleChange(key, e.target.value)}
          placeholder={prop.format === 'uri' ? 'https://...' : undefined}
        />
      );
    }

    // number / integer
    if (type === 'number' || type === 'integer') {
      return (
        <Input
          id={`cfg-${key}`}
          type="number"
          value={value != null ? String(value) : ''}
          min={prop.minimum as number | undefined}
          max={prop.maximum as number | undefined}
          onChange={(e) => handleChange(key, e.target.value === '' ? undefined : Number(e.target.value))}
        />
      );
    }

    // boolean
    if (type === 'boolean') {
      return (
        <label className="flex items-center gap-2 text-sm">
          <input
            id={`cfg-${key}`}
            type="checkbox"
            checked={!!value}
            onChange={(e) => handleChange(key, e.target.checked)}
            className="rounded border-line"
          />
          {titleCase(key)}
        </label>
      );
    }

    // array + filter_rule shape
    if (type === 'array' && prop.items && isFilterRuleShape(prop.items)) {
      return (
        <FilterRulesTable
          rules={(value as FilterRule[]) ?? []}
          onChange={(rules) => handleChange(key, rules)}
        />
      );
    }

    // array + items.type='string' → tag input
    if (type === 'array' && (prop.items as Record<string, unknown>)?.type === 'string') {
      return (
        <Input
          id={`cfg-${key}`}
          value={Array.isArray(value) ? (value as string[]).join(', ') : ''}
          onChange={(e) => handleChange(key, e.target.value.split(',').map((v) => v.trim()).filter(Boolean))}
          placeholder={intl.formatMessage({ id: 'builder.config.commaSeparated', defaultMessage: 'Comma-separated values' })}
        />
      );
    }

    // object → JSON textarea fallback
    if (type === 'object') {
      return (
        <textarea
          id={`cfg-${key}`}
          className="h-24 w-full rounded border border-line bg-paper px-2 py-1 font-mono text-xs"
          value={value != null ? JSON.stringify(value, null, 2) : ''}
          onChange={(e) => {
            try { handleChange(key, JSON.parse(e.target.value)); } catch { /* allow invalid JSON while typing */ }
          }}
        />
      );
    }

    // fallback
    return (
      <Input
        id={`cfg-${key}`}
        value={value != null ? String(value) : ''}
        onChange={(e) => handleChange(key, e.target.value)}
      />
    );
  }
}
