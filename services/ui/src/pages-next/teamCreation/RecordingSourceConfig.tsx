// Recording fetch-source panel — SUBSUMES the old AgentSourceSection recording affordance
// (now deleted) so there is ONE shared surface (rules.md §3.5). Shows the
// taught/untaught status (keyed off the op's recording_id; a rec_pending_* placeholder counts as
// NOT taught, mirroring fetch_sources.is_pending_recording + draftReducer.isTaught) and the
// "Dạy agent (ghi lại thao tác)" CTA that opens the EXISTING Recording Studio / review flow
// (reuse — recording CAPTURE is not rebuilt here). Optional dynamic_params / session_phase_end
// live behind an advanced disclosure and persist via setFetchSource(source='recording').
import { useCallback, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FormattedMessage, useIntl } from 'react-intl';
import { Video, CheckCircle2, AlertTriangle, Loader2, Save, Plus, Trash2 } from 'lucide-react';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { Button } from '@/components/ui/button';
import { INPUT_CLS } from './opChainUi';
import type { SpecOperation } from '@/types/agent-spec';
import type { OnFetchSourceSaved } from './FetchSourceConfig';

type KV = { k: string; v: string };
const toKV = (o: unknown): KV[] =>
  o && typeof o === 'object'
    ? Object.entries(o as Record<string, unknown>).map(([k, v]) => ({ k, v: String(v) }))
    : [];

interface RecordingSourceConfigProps {
  sessionId: string;
  agentId: string;
  op: SpecOperation;
  onSaved?: OnFetchSourceSaved;
}

export function RecordingSourceConfig({ sessionId, agentId, op, onSaved }: RecordingSourceConfigProps) {
  const intl = useIntl();
  const navigate = useNavigate();
  const p = (op.params ?? {}) as Record<string, unknown>;
  const recordingId = typeof p.recording_id === 'string' ? p.recording_id : '';
  // "Đã dạy" is derived: a real recording_id that is not a rec_pending_* placeholder.
  const taught = recordingId.length > 0 && !recordingId.startsWith('rec_pending_');

  const [dynRows, setDynRows] = useState<KV[]>(toKV(p.dynamic_params));
  const [phaseEnd, setPhaseEnd] = useState(p.session_phase_end != null ? String(p.session_phase_end) : '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Open the EXISTING Recording Studio (untaught) or review (taught). Carry the teams context
  // so the teach sub-flow returns to the Đề xuất step after activation (mirror the old section).
  const openTeach = useCallback(() => {
    const ctx = sessionId ? `?from=teams&session=${encodeURIComponent(sessionId)}` : '';
    navigate(taught
      ? `/builder/agents/${agentId}/recordings/${recordingId}/review${ctx}`
      : `/builder/agents/${agentId}/recording-studio${ctx}`);
  }, [navigate, taught, agentId, recordingId, sessionId]);

  const saveAdvanced = useCallback(async () => {
    if (!sessionId) return;
    setSaving(true);
    setError(null);
    try {
      const config: Record<string, unknown> = {};
      // Preserve the taught binding (recording_id is recording-specific, not source-agnostic).
      if (recordingId) config.recording_id = recordingId;
      const dynamic: Record<string, string> = {};
      for (const r of dynRows) if (r.k.trim()) dynamic[r.k.trim()] = r.v;
      if (Object.keys(dynamic).length) config.dynamic_params = dynamic;
      if (phaseEnd.trim()) {
        const n = Number(phaseEnd);
        if (Number.isFinite(n) && n >= 0) config.session_phase_end = Math.round(n);
      }
      const r = await api.setFetchSource(sessionId, agentId, op.id, 'recording', config);
      onSaved?.(r);
    } catch (e) {
      setError(formatApiError(e, intl));
    } finally {
      setSaving(false);
    }
  }, [sessionId, agentId, op.id, recordingId, dynRows, phaseEnd, onSaved, intl]);

  if (op.kind !== 'fetch' || String(p.source) !== 'recording') return null;

  return (
    <div className="space-y-2.5" data-testid={`recording-config-${agentId}-${op.id}`}>
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Video className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
        <FormattedMessage
          id="fetch_source.recording.note"
          defaultMessage="Agent tự mở cổng, đăng nhập và tải tệp — cần dạy (ghi lại thao tác) một lần."
        />
      </p>

      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="h-8 text-xs"
          data-testid={`recording-teach-btn-${agentId}`}
          onClick={openTeach}
        >
          <Video className="mr-1 h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          {taught
            ? <FormattedMessage id="agent_profile.teach.view_edit" defaultMessage="Xem/sửa bản ghi" />
            : <FormattedMessage id="fetch_source.recording.teach_cta" defaultMessage="Dạy agent (ghi lại thao tác)" />}
        </Button>
        <span
          data-testid={`recording-status-${agentId}`}
          className={`flex items-center gap-1 text-xs ${taught ? 'text-status-ok' : 'text-status-warn'}`}
        >
          {taught
            ? <><CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" /><FormattedMessage id="team_creation.propose.taught" defaultMessage="Đã dạy" /></>
            : <><AlertTriangle className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" /><FormattedMessage id="team_creation.propose.needs_teaching" defaultMessage="Cần dạy" /></>}
        </span>
      </div>

      {/* Advanced — optional dynamic_params + session_phase_end (power-user disclosure). */}
      <details className="group rounded-md border border-dashed border-line-soft/80" data-testid={`recording-advanced-${agentId}`}>
        <summary className="flex cursor-pointer list-none items-center gap-1.5 px-2 py-1.5 text-[11px] font-medium text-muted-foreground">
          <span className="inline-block transition-transform group-open:rotate-90" aria-hidden="true">›</span>
          <FormattedMessage id="fetch_source.recording.advanced" defaultMessage="Tuỳ chọn nâng cao" />
        </summary>
        <div className="space-y-2 px-2 pb-2">
          <div className="space-y-1">
            <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
              <FormattedMessage id="fetch_source.recording.dynamic_params" defaultMessage="Tham số động (điền lúc chạy)" />
            </span>
            <div className="flex flex-col gap-1" data-testid={`recording-dynparams-${agentId}`}>
              {dynRows.map((r, i) => (
                <div key={i} className="flex items-center gap-1">
                  <input
                    className={`${INPUT_CLS} w-32`}
                    value={r.k}
                    aria-label={intl.formatMessage({ id: 'fetch_source.recording.param_key', defaultMessage: 'Tên tham số' })}
                    placeholder={intl.formatMessage({ id: 'fetch_source.recording.param_key', defaultMessage: 'Tên tham số' })}
                    onChange={(e) => setDynRows((rows) => rows.map((x, j) => (j === i ? { ...x, k: e.target.value } : x)))}
                  />
                  <input
                    className={`${INPUT_CLS} flex-1`}
                    value={r.v}
                    aria-label={intl.formatMessage({ id: 'fetch_source.recording.param_value', defaultMessage: 'Giá trị mặc định' })}
                    placeholder={intl.formatMessage({ id: 'fetch_source.recording.param_value', defaultMessage: 'Giá trị mặc định' })}
                    onChange={(e) => setDynRows((rows) => rows.map((x, j) => (j === i ? { ...x, v: e.target.value } : x)))}
                  />
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    className="h-7 w-7 p-0"
                    onClick={() => setDynRows((rows) => rows.filter((_, j) => j !== i))}
                    aria-label={intl.formatMessage({ id: 'fetch_source.recording.param_remove', defaultMessage: 'Xoá tham số' })}
                  >
                    <Trash2 className="h-3 w-3" aria-hidden="true" />
                  </Button>
                </div>
              ))}
              <button
                type="button"
                className="self-start text-[11px] text-accent hover:underline"
                data-testid={`recording-dynparams-add-${agentId}`}
                onClick={() => setDynRows((rows) => [...rows, { k: '', v: '' }])}
              >
                <Plus className="inline h-3 w-3" aria-hidden="true" />{' '}
                <FormattedMessage id="fetch_source.recording.param_add" defaultMessage="Thêm tham số" />
              </button>
            </div>
          </div>

          <label className="flex flex-col gap-1" htmlFor={`recording-phase-end-${agentId}`}>
            <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
              <FormattedMessage id="fetch_source.recording.session_phase_end" defaultMessage="Bước kết thúc đăng nhập" />
            </span>
            <input
              id={`recording-phase-end-${agentId}`}
              className={`${INPUT_CLS} w-24`}
              inputMode="numeric"
              value={phaseEnd}
              placeholder="0"
              data-testid={`recording-phase-end-${agentId}`}
              onChange={(e) => setPhaseEnd(e.target.value)}
            />
          </label>

          {error && <p className="text-[11px] text-status-err" role="alert" data-testid={`recording-config-error-${agentId}`}>{error}</p>}

          <Button
            type="button"
            size="sm"
            className="h-8 text-xs"
            disabled={saving || !sessionId}
            data-testid={`recording-config-save-${agentId}`}
            onClick={() => void saveAdvanced()}
          >
            {saving ? <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <Save className="mr-1 h-3.5 w-3.5" aria-hidden="true" />}
            <FormattedMessage id="fetch_source.recording.save" defaultMessage="Lưu tuỳ chọn ghi" />
          </Button>
        </div>
      </details>
    </div>
  );
}
