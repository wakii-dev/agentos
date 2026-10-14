import { useCallback, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Loader2, Save } from 'lucide-react';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { Button } from '@/components/ui/button';
import { INPUT_CLS } from './opChainUi';
import type { SpecOperation } from '@/types/agent-spec';

export function UrlSourceConfig({ sessionId, agentId, op, onSaved }: {
  sessionId: string; agentId: string; op: SpecOperation; onSaved?: () => void;
}) {
  const intl = useIntl();
  const params = (op.params ?? {}) as Record<string, unknown>;
  const [url, setUrl] = useState(String(params.url ?? ''));
  const [timeout, setTimeout] = useState(String(params.timeout_seconds ?? '30'));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = useCallback(async () => {
    setSaving(true); setError(null);
    try {
      const timeoutSeconds = Number(timeout);
      await api.setFetchSource(sessionId, agentId, op.id, 'url', {
        url: url.trim(),
        timeout_seconds: Number.isFinite(timeoutSeconds) && timeoutSeconds > 0
          ? Math.round(timeoutSeconds) : 30,
      });
      onSaved?.();
    } catch (e) { setError(formatApiError(e, intl)); } finally { setSaving(false); }
  }, [sessionId, agentId, op.id, url, timeout, onSaved, intl]);

  if (op.kind !== 'fetch' || String(params.source) !== 'url') return null;
  return (
    <div className="mt-2 space-y-2 rounded-md border border-line-soft bg-paper-2/40 p-3" data-testid={`url-config-${agentId}-${op.id}`}>
      <label className="flex flex-col gap-1">
        <span className="text-[10px] uppercase tracking-wide text-muted-foreground"><FormattedMessage id="url_config.url" defaultMessage="Document URL" /></span>
        <input className={INPUT_CLS} value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/report.pdf" type="url" />
      </label>
      <label className="flex flex-col gap-1">
        <span className="text-[10px] uppercase tracking-wide text-muted-foreground"><FormattedMessage id="url_config.timeout" defaultMessage="Timeout (seconds)" /></span>
        <input className={`${INPUT_CLS} w-32`} value={timeout} onChange={(e) => setTimeout(e.target.value)} type="number" min={1} max={120} />
      </label>
      {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
      <Button type="button" size="sm" onClick={() => void save()} disabled={saving || !sessionId || !url.trim()}>
        {saving ? <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <Save className="mr-1 h-3.5 w-3.5" aria-hidden="true" />}
        <FormattedMessage id="url_config.save" defaultMessage="Save URL" />
      </Button>
    </div>
  );
}
