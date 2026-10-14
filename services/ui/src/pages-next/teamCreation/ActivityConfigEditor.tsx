import { useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Loader2, Settings2 } from 'lucide-react';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { Button } from '@/components/ui/button';
import { AgentConfigPanel } from '@/components/builder/AgentConfigPanel';

interface Props {
  sessionId: string;
  agentId: string;
  archetype: string;
  config: Record<string, unknown>;
  columns?: string[];
  onSaved?: () => void;
}

export function ActivityConfigEditor({ sessionId, agentId, archetype, config, columns = [], onSaved }: Props) {
  const intl = useIntl();
  const [draft, setDraft] = useState(config);
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    try {
      await api.teamActivityConfig(sessionId, agentId, draft);
      toast.success(intl.formatMessage({
        id: 'team_creation.activity_config.saved', defaultMessage: 'Đã lưu cấu hình.',
      }));
      onSaved?.();
    } catch (error) {
      toast.error(formatApiError(error, intl));
    } finally {
      setSaving(false);
    }
  };

  return (
    <details className="group mt-2 rounded-md border border-line-soft bg-paper-2/40" onClick={(e) => e.stopPropagation()}>
      <summary className="flex cursor-pointer list-none items-center gap-1.5 px-3 py-2 text-xs font-semibold text-muted-foreground">
        <span className="inline-block transition-transform group-open:rotate-90" aria-hidden="true">›</span>
        <Settings2 className="h-3.5 w-3.5" aria-hidden="true" />
        <FormattedMessage id="team_creation.activity_config.title" defaultMessage="Cấu hình" />
      </summary>
      <div className="space-y-3 px-3 pb-3">
        <AgentConfigPanel
          stepType={archetype}
          config={draft}
          onChange={setDraft}
          columnOptions={columns}
        />
        <Button size="sm" onClick={() => void save()} disabled={saving}>
          {saving && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
          <FormattedMessage id="common.save" defaultMessage="Lưu" />
        </Button>
      </div>
    </details>
  );
}
