// Step-5 success-card inline schedule editor (R-3 / R-4, Issue 3 + 4).
//
// Extracted from TeamCreation.tsx (already ~1.7k LOC) so the post-activate
// "Chỉnh sửa lịch chạy" flow doesn't bloat the page. It owns ONLY its own local
// edit state (mode radio + a natural-language schedule input) and saves through
// the injected onSave callback. It does NOT parse cron: the natural-language
// string is sent verbatim to the backend, which derives the cron via
// parse_schedule (see PINNED API CONTRACT item 5).
//
// relative-date-inputs (RD-4) wiring: when the workflow declares date inputs (from a
// recording's runtime params), the shared RelativeDateInputs control is mounted so an
// AUTO schedule can compute D-1 / last-month / etc. against each firing. The workflow
// is already activated here, so cron + timezone + current default_inputs come from the
// live schedule (api.getSchedule) — the preview resolves against that cron's next-fire.
import { useState, useCallback, useEffect, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { FormattedMessage, useIntl } from 'react-intl';
import { Loader2 } from 'lucide-react';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { RelativeDateInputs, type DateInputDecl } from '@/components/schedule/RelativeDateInputs';
import { ErrorMessage } from '@/components/composite/ErrorMessage';

export type ScheduleMode = 'auto' | 'manual';

interface ScheduleEditorProps {
  /** The activated workflow's id — drives the date-input fetch + relative-date preview. */
  workflowId: string;
  /** Mode currently in effect (from the activation result). Seeds the radio. */
  initialMode: ScheduleMode;
  /** Natural-language schedule the user originally typed (auto only). Seeds input. */
  initialSchedule: string;
  /** Persist handler. `schedule` is the NL string (empty for manual); `defaultInputs`
   *  carries the relative-date descriptors for an auto schedule. Resolves on success;
   *  the caller toasts + closes. Rejects → this editor surfaces an inline error and
   *  stays open so the edit isn't lost. */
  onSave: (mode: ScheduleMode, schedule: string, defaultInputs?: Record<string, unknown>) => Promise<void>;
  onCancel: () => void;
}

export function ScheduleEditor({ workflowId, initialMode, initialSchedule, onSave, onCancel }: ScheduleEditorProps) {
  const intl = useIntl();
  const [mode, setMode] = useState<ScheduleMode>(initialMode);
  const [schedule, setSchedule] = useState(initialSchedule);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<unknown>(null);
  // default_inputs holds the schedule's per-run inputs — literal values and/or
  // relative-date descriptors ({relative, format}) the resolver expands each firing.
  const [defaultInputs, setDefaultInputs] = useState<Record<string, unknown>>({});

  // The workflow's declared date inputs (name + captured format) drive which
  // relative-date controls to render — same derivation as ScheduleSection.
  const workflowQuery = useQuery({
    queryKey: ['workflow', workflowId],
    queryFn: () => api.workflow(workflowId) as Promise<{ inputs?: Array<{ name: string; type: string; format?: string; description?: string }>; definition?: { inputs?: Array<{ name: string; type: string; format?: string; description?: string }> } }>,
    enabled: !!workflowId,
  });

  const dateInputs = useMemo<DateInputDecl[]>(() => {
    const raw = workflowQuery.data;
    const inputs = raw?.inputs ?? raw?.definition?.inputs ?? [];
    return inputs
      .filter((i) => i.type === 'date')
      .map((i) => ({ name: i.name, format: i.format, description: i.description }));
  }, [workflowQuery.data]);

  // The live schedule (created at activation) supplies the cron + timezone the preview
  // resolves against, and any previously-saved default_inputs to seed the editor.
  const scheduleQuery = useQuery({
    queryKey: ['schedule', workflowId],
    queryFn: () => api.getSchedule(workflowId),
    enabled: !!workflowId && dateInputs.length > 0,
  });
  const liveSchedule = scheduleQuery.data?.schedule;
  const cron = liveSchedule?.cron_expression || '';
  const timezone = liveSchedule?.timezone || 'Asia/Ho_Chi_Minh';

  useEffect(() => {
    if (liveSchedule?.default_inputs) {
      setDefaultInputs((liveSchedule.default_inputs as Record<string, unknown>) || {});
    }
  }, [liveSchedule]);

  const handleSave = useCallback(async () => {
    setSaving(true);
    setSaveError(null);
    try {
      // Manual mode carries no schedule; auto sends the verbatim NL string + the
      // relative-date descriptors so each firing resolves them fresh.
      await onSave(
        mode,
        mode === 'auto' ? schedule.trim() : '',
        mode === 'auto' ? defaultInputs : undefined,
      );
    } catch (error) {
      setSaveError(error);
    } finally {
      setSaving(false);
    }
  }, [mode, schedule, defaultInputs, onSave]);

  return (
    <div data-testid="tc-schedule-editor" className="mt-3 space-y-3 rounded-md border border-line-soft bg-paper-2 p-3">
      <fieldset>
        <legend className="text-sm font-medium">
          <FormattedMessage id="team_creation.activate.schedule_mode" />
        </legend>
        <div className="mt-1 flex flex-col gap-1.5">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="tc-edit-schedule-mode"
              data-testid="tc-schedule-mode-auto"
              checked={mode === 'auto'}
              onChange={() => { setMode('auto'); setSaveError(null); }}
            />
            <FormattedMessage id="team_creation.activate.schedule_mode_auto" />
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="tc-edit-schedule-mode"
              data-testid="tc-schedule-mode-manual"
              checked={mode === 'manual'}
              onChange={() => { setMode('manual'); setSaveError(null); }}
            />
            <FormattedMessage id="team_creation.activate.schedule_mode_manual" />
          </label>
        </div>
      </fieldset>

      {mode === 'auto' ? (
        <>
          {saveError !== null ? (
            <ErrorMessage id="tc-schedule-edit-error" error={saveError} surface="team_creation.schedule_editor" />
          ) : null}
          <div>
            <label htmlFor="tc-schedule-edit-input" className="text-sm font-medium">
              <FormattedMessage id="team_creation.activate.schedule" />
            </label>
            <Input
              id="tc-schedule-edit-input"
              data-testid="tc-schedule-edit-input"
              className="mt-1"
              value={schedule}
              onChange={(e) => { setSchedule(e.target.value); setSaveError(null); }}
              placeholder={intl.formatMessage({ id: 'team_creation.activate.schedule_placeholder' })}
              aria-invalid={saveError !== null}
              aria-describedby={saveError !== null ? 'tc-schedule-edit-error' : undefined}
            />
          </div>
          {dateInputs.length > 0 && (
            <RelativeDateInputs
              workflowId={workflowId}
              cron={cron}
              timezone={timezone}
              dateInputs={dateInputs}
              value={defaultInputs}
              onChange={setDefaultInputs}
            />
          )}
        </>
      ) : (
        <p data-testid="tc-schedule-edit-manual-hint" className="text-xs text-muted-foreground">
          <FormattedMessage id="team_creation.activate.manual_mode_hint" />
        </p>
      )}

      <div className="flex gap-2 justify-end">
        <Button data-testid="tc-schedule-edit-cancel" variant="ghost" size="sm" onClick={onCancel} disabled={saving}>
          <FormattedMessage id="team_creation.activate.confirm.cancel" />
        </Button>
        <Button data-testid="tc-schedule-edit-save" size="sm" onClick={handleSave} disabled={saving}>
          {saving && <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden="true" />}
          <FormattedMessage id="team_creation.activate.edit_schedule" />
        </Button>
      </div>
    </div>
  );
}
