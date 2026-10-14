// UX: a fetch agent's data SOURCE (browser recording vs file upload vs api/live) is a
// small fixed enum — steering it via LLM chat is unreliable, so this is a direct
// dropdown. Picking an option calls the non-LLM PATCH
// (api.setFetchSource → /operations/{op}/fetch-source); the backend rewrites the op's
// params canonically + persists, and onSaved reloads so the card reflects it
// immediately. A per-source hint tells the user what that source means at run time.
import { useState, useCallback } from 'react';
import { useIntl } from 'react-intl';
import { Loader2, Globe, Upload, Plug, Radio, Link } from 'lucide-react';
import { api } from '@/lib/api';
import { useBuilderKinds } from '@/hooks/useBuilderKinds';
import { formatApiError } from '@/lib/api-errors';
import type { SpecOperation } from '@/types/agent-spec';

// Mirrors operation_kinds.schema.json params_fetch.source. Labels are VN i18n strings
// (the dropdown is user-facing). Order = most-common first. EXPORTED as the single SoT for
// the source-type options so the intake-stage per-source picker reuses the SAME list (no
// duplication) instead of a second hardcoded copy.
export const SOURCES = [
  { id: 'recording', icon: Globe,
    label: { id: 'fetch_source.recording', defaultMessage: 'Ghi & phát lại trình duyệt' },
    hint: { id: 'fetch_source.recording.hint', defaultMessage: 'Agent tự mở cổng, đăng nhập và tải tệp — cần dạy (ghi lại thao tác) một lần.' } },
  { id: 'upload', icon: Upload,
    label: { id: 'fetch_source.upload', defaultMessage: 'Người dùng tải tệp lên' },
    hint: { id: 'fetch_source.upload.hint', defaultMessage: 'Người chạy sẽ tải tệp lên ở mỗi lượt chạy.' } },
  { id: 'api', icon: Plug,
    label: { id: 'fetch_source.api', defaultMessage: 'Gọi API' },
    hint: { id: 'fetch_source.api.hint', defaultMessage: 'Lấy dữ liệu qua API/URL.' } },
  { id: 'live', icon: Radio,
    label: { id: 'fetch_source.live', defaultMessage: 'Kết nối trực tiếp' },
    hint: { id: 'fetch_source.live.hint', defaultMessage: 'Nguồn dữ liệu trực tiếp.' } },
  { id: 'url', icon: Link,
    label: { id: 'fetch_source.url', defaultMessage: 'Đường dẫn tài liệu' },
    hint: { id: 'fetch_source.url.hint', defaultMessage: 'Tải nội dung một tài liệu web công khai qua URL.' } },
] as const;

type SourceId = (typeof SOURCES)[number]['id'];

interface FetchSourcePickerProps {
  sessionId: string;
  agentId: string;
  op: SpecOperation;
  /** Reload the team so the card reflects the rewritten op (mirror AgentOperationsList). */
  onSaved?: () => void;
}

/** Renders the dropdown ONLY for a fetch op; returns null otherwise (caller can call
 *  unconditionally per op). */
export function FetchSourcePicker({ sessionId, agentId, op, onSaved }: FetchSourcePickerProps) {
  const intl = useIntl();
  const { fetch_sources: catalogSources } = useBuilderKinds();
  const current = String((op.params as Record<string, unknown> | undefined)?.source ?? 'upload') as SourceId;
  const [value, setValue] = useState<SourceId>(
    SOURCES.some((s) => s.id === current) ? current : 'upload');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const change = useCallback(async (next: SourceId) => {
    if (next === value || saving) return;
    const prev = value;
    setValue(next);          // optimistic — revert on error
    setSaving(true);
    setError(null);
    try {
      await api.setFetchSource(sessionId, agentId, op.id, next);
      onSaved?.();
    } catch (e) {
      setValue(prev);
      setError(formatApiError(e, intl));
    } finally {
      setSaving(false);
    }
  }, [value, saving, sessionId, agentId, op.id, onSaved, intl]);

  if (op.kind !== 'fetch') return null;

  const meta = SOURCES.find((s) => s.id === value) ?? SOURCES[1];
  const Icon = meta.icon;
  const disabled = saving || !sessionId;

  return (
    <div className="mt-1.5 flex flex-col gap-1" onClick={(e) => e.stopPropagation()}>
      <div className="flex items-center gap-2">
        <Icon className="h-3.5 w-3.5 shrink-0 text-muted-foreground" strokeWidth={1.75} aria-hidden="true" />
        <span className="text-xs font-medium text-muted-foreground">
          {intl.formatMessage({ id: 'fetch_source.label', defaultMessage: 'Nguồn dữ liệu' })}
        </span>
        <div className="relative">
          <select
            data-testid={`fetch-source-${agentId}-${op.id}`}
            className="h-7 rounded-md border border-line-soft bg-paper px-2 pr-6 text-xs text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
            value={value}
            disabled={disabled}
            onChange={(e) => void change(e.target.value as SourceId)}
          >
            {SOURCES.filter((s) => catalogSources.includes(s.id)).map((s) => (
              <option key={s.id} value={s.id}>
                {intl.formatMessage(s.label)}
              </option>
            ))}
          </select>
        </div>
        {saving && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" aria-hidden="true" />}
      </div>
      <p className="ml-5 text-[11px] leading-snug text-muted-foreground">
        {intl.formatMessage(meta.hint)}
      </p>
      {error && <p className="ml-5 text-[11px] text-status-err" role="alert">{error}</p>}
    </div>
  );
}
