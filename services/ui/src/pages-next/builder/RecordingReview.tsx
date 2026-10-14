import { useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { FormattedMessage, useIntl } from 'react-intl';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Check, X, Play, Zap, RotateCw, Download, ChevronDown, ChevronRight, Pencil, AlertTriangle, GitCompare, History } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { DatePicker } from '@/components/composite/DatePicker';
import { api } from '@/lib/api'; import { qk } from '@/lib/queryKeys'; // TD-0080: one session-list key producer
import { findDateRangeViolations } from '@/lib/dateRange';
import type { Recording, RecordingStep, ReplayResult } from '@/types/api';

// Recorded steps parameterize runtime inputs (e.g. a date range) as
// `{{runtime.date_from}}`. Test Run must supply a value for each placeholder or the
// replay fails preflight with "Missing dynamic_param: <key>". Extract the keys so
// the UI can prompt for them before running.
const RUNTIME_PARAM_RE = /\{\{runtime\.([^}]+)\}\}/g;

function extractDynamicParams(steps: RecordingStep[]): string[] {
  const keys = new Set<string>();
  for (const s of steps) {
    for (const text of [s.value, s.url]) {
      if (!text) continue;
      RUNTIME_PARAM_RE.lastIndex = 0;
      let m: RegExpExecArray | null;
      while ((m = RUNTIME_PARAM_RE.exec(text))) keys.add(m[1].trim());
    }
  }
  return [...keys];
}

function isDateParam(key: string): boolean {
  const k = key.toLowerCase();
  return k.includes('date') || k.includes('ngay');
}

// Sensible starting value so the common case (a date range) needs no typing:
// range-start → 1st of this month, range-end/other dates → today, in dd/mm/yyyy
// (the format VN finance portals expect, matching DatePicker's FMT). Always editable.
function defaultParamValue(key: string): string {
  if (isDateParam(key)) {
    const d = new Date();
    if (key.toLowerCase().includes('from') || key.toLowerCase().includes('start')) d.setDate(1);
    const dd = String(d.getDate()).padStart(2, '0');
    const mm = String(d.getMonth() + 1).padStart(2, '0');
    return `${dd}/${mm}/${d.getFullYear()}`;
  }
  return '';
}

export default function RecordingReview() {
  const { agentId, recordingId } = useParams<{ agentId: string; recordingId: string }>();
  const navigate = useNavigate();
  const intl = useIntl();
  const queryClient = useQueryClient();
  // When launched from the teams/new teach flow we return to the Đề xuất step
  // (marking this agent as taught) instead of the /builder dashboard.
  const [searchParams] = useSearchParams();
  const fromTeams = searchParams.get('from') === 'teams';
  const ctxQuery = searchParams.toString() ? `?${searchParams.toString()}` : '';

  const { data: recording, isLoading } = useQuery<Recording>({
    queryKey: ['recording', agentId, recordingId],
    queryFn: () => api.recordingGet(agentId!, recordingId!) as unknown as Promise<Recording>,
    enabled: !!agentId && !!recordingId,
  });

  const { data: versions } = useQuery({
    queryKey: ['recording-versions', agentId, recordingId],
    queryFn: () => api.recordingVersions(agentId!, recordingId!),
    enabled: !!agentId && !!recordingId,
  });

  // Captured login sessions the user can run the replay with. Lets a session-less
  // recording (or one whose bound session expired) be Test-Run AUTHENTICATED by
  // picking a session here — the BE uses body.session_id over the recording's own
  // session_ref. Empty selection = use whatever the recording already has.
  const { data: sessionList } = useQuery({
    queryKey: qk.sessions(),
    queryFn: () => api.listSessions(),
    enabled: !!agentId && !!recordingId,
  });
  const capturedSessions = (sessionList || []).filter((s) => s.status === 'captured');

  const [testResult, setTestResult] = useState<ReplayResult | null>(null);
  const [pickedSessionId, setPickedSessionId] = useState('');
  const [expandedStep, setExpandedStep] = useState<number | null>(null);
  const [compareToId, setCompareToId] = useState<string | null>(null);
  const [diffResult, setDiffResult] = useState<{ added: Array<Record<string, unknown>>; removed: Array<Record<string, unknown>>; changed: Array<{ seq: number; field: string; old: unknown; new: unknown }> } | null>(null);
  const [paramValues, setParamValues] = useState<Record<string, string>>({});

  // Runtime params this recording needs at replay (re-derived each render from the
  // loaded steps). paramFor falls back to a sensible default so the user can run
  // immediately and tweak only when needed.
  const dynParams = extractDynamicParams(recording?.recorded_steps || []);
  const paramFor = (k: string) => paramValues[k] ?? defaultParamValue(k);

  // Inverted date-range guard (from > to) over the EFFECTIVE param values that Test
  // Run would send. A bad range injected into the portal picker via fill() never
  // commits, so the replay would hang at export until timeout — block it up-front.
  // Generic by field name + strict (from == to, a single-day range, is allowed).
  const effectiveParams = Object.fromEntries(dynParams.map((k) => [k, paramFor(k)]));
  const dateRangeViolations = findDateRangeViolations(effectiveParams);

  const testRunMutation = useMutation({
    // The replay now runs as a BACKGROUND job (a legacy portal can take tens of
    // minutes): POST returns {status:'running', invocation_id}, then we POLL the
    // status endpoint until the job is terminal. A stale-session check still fails
    // fast and returns a terminal result synchronously.
    mutationFn: async (): Promise<ReplayResult> => {
      const started = await api.recordingTestRun(agentId!, recordingId!, {
        dynamic_params: Object.fromEntries(dynParams.map((k) => [k, paramFor(k)])),
        session_id: pickedSessionId || null,
      });
      if (started.status !== 'running' || !started.invocation_id) {
        return started as unknown as ReplayResult; // fast-fail / synchronous terminal
      }
      const invId = started.invocation_id;
      // Seed a running state immediately so the steps list shows "running" without
      // waiting for the first poll (the POST reply carries no step counts).
      setTestResult({
        status: 'running', steps_completed: 0, current_step_seq: null,
        total_steps: recording?.recorded_steps?.length ?? 0, downloads: [], screenshots: [],
        error: null, failed_step_seq: null, duration_ms: 0,
      } as ReplayResult);
      const deadline = Date.now() + 60 * 60 * 1000; // BI export can take ~40 min — wait up to 60
      for (;;) {
        await new Promise((r) => setTimeout(r, 5000));
        const st = await api.recordingTestRunStatus(agentId!, recordingId!, invId);
        // Surface live per-step progress each poll (steps_completed / current_step_seq)
        // so the UI advances the running-step spinner while the replay is in flight.
        setTestResult(st as unknown as ReplayResult);
        if (st.status && st.status !== 'running') return st as unknown as ReplayResult;
        if (Date.now() > deadline) {
          return { ...(st as object), status: 'failed',
                   error: intl.formatMessage({ id: 'recording_review.timeout',
                     defaultMessage: 'Hết thời gian chờ (60 phút) — báo cáo có thể vẫn đang được tạo trên cổng.' }),
                 } as unknown as ReplayResult;
        }
      }
    },
    onSuccess: (data) => setTestResult(data as ReplayResult),
    onError: (err: Error) => toast.error(err.message),
  });

  const activateMutation = useMutation({
    // Bind the recording to the agent via the dedicated config endpoint
    // (PUT /agents/{id}/config → {config}). The previous call sent `config_json`
    // to PUT /agents/{id}, which the API ignores (it reads `config`), so it
    // always 400'd "nothing to update" and — with no onError — failed silently.
    mutationFn: () => api.updateAgentConfig(agentId!, { recording_id: recordingId, access_method: 'browser_recording' }),
    onSuccess: () => {
      toast.success(intl.formatMessage({ id: 'recording_review.activated', defaultMessage: 'Recording đã được kích hoạt' }));
      if (fromTeams) {
        // Back to Đề xuất via the ?session= anchor. The recording was just persisted
        // to agents.config_json, so resume hydrates the "Đã dạy" badge + propose phase
        // from the backend (F-31) — no need to carry ?taught/&rid.
        const teamSession = searchParams.get('session');
        navigate(teamSession ? `/teams/new?session=${encodeURIComponent(teamSession)}` : '/teams');
      } else {
        // Builder editor retired — land on the AI teams home instead.
        navigate('/teams');
      }
    },
    onError: (err: Error) => toast.error(
      intl.formatMessage({ id: 'recording_review.activate_failed', defaultMessage: 'Không lưu được bản ghi: {msg}' }, { msg: err.message }),
    ),
  });

  const rerecordMutation = useMutation({
    mutationFn: () => api.recordingRerecord(agentId!, recordingId!),
    onSuccess: () => navigate(`/builder/agents/${agentId}/recording-studio${ctxQuery}`),
    onError: (err: Error) => toast.error(err.message),
  });

  const rollbackMutation = useMutation({
    mutationFn: (targetId: string) => api.recordingRollback(agentId!, targetId),
    onSuccess: () => {
      toast.success(intl.formatMessage({ id: 'recording_versions.rollback_success', defaultMessage: 'Đã khôi phục phiên bản thành công' }));
      queryClient.invalidateQueries({ queryKey: ['recording', agentId, recordingId] });
      queryClient.invalidateQueries({ queryKey: ['recording-versions', agentId, recordingId] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const diffMutation = useMutation({
    mutationFn: (otherRid: string) => api.recordingDiff(agentId!, recordingId!, otherRid),
    onSuccess: (data) => setDiffResult(data),
    onError: (err: Error) => toast.error(err.message),
  });

  if (isLoading) {
    return <div className="p-6 text-sm text-muted-foreground"><FormattedMessage id="common.loading" defaultMessage="Đang tải..." /></div>;
  }

  if (!recording) {
    return <div className="p-6 text-sm text-muted-foreground"><FormattedMessage id="recording_review.not_found" defaultMessage="Không tìm thấy bản ghi" /></div>;
  }

  const steps = recording.recorded_steps || [];

  const getStepIcon = (step: RecordingStep, idx: number) => {
    if (!testResult) return null;
    // The step currently executing (matched by seq, so session_phase_end skipping
    // earlier login steps doesn't shift the highlight) → spinning indicator.
    if (testResult.status === 'running' && step.seq === testResult.current_step_seq)
      return <RotateCw className="h-3.5 w-3.5 text-status-info animate-spin" />;
    if (idx < testResult.steps_completed) return <Check className="h-3.5 w-3.5 text-status-ok" />;
    if (idx === testResult.failed_step_seq) return <X className="h-3.5 w-3.5 text-status-err" />;
    return null;
  };

  return (
    <div className="flex flex-col h-full p-6 max-w-4xl mx-auto">
      {/* Needs rerecord alert */}
      {recording.status === 'needs_rerecord' && (
        <div className="mb-4 flex items-center gap-3 p-3 rounded-lg bg-status-warn-bg border border-status-warn-ink/20">
          <AlertTriangle className="h-5 w-5 text-status-warn-ink shrink-0" />
          <span className="text-sm text-status-warn-ink flex-1">
            <FormattedMessage id="recording_versions.needs_rerecord_alert" defaultMessage="Portal đã thay đổi, cần dạy lại" />
          </span>
          <Button size="sm" onClick={() => rerecordMutation.mutate()} disabled={rerecordMutation.isPending}>
            <RotateCw className="h-3.5 w-3.5" />
            <FormattedMessage id="recording_versions.rerecord_btn" defaultMessage="Ghi lại" />
          </Button>
        </div>
      )}

      {/* Header */}
      <div className="flex items-center gap-3 mb-6">
        <h1 className="text-lg font-semibold text-ink">
          <FormattedMessage id="recording_review.title" defaultMessage="Xem lại bản ghi" />
        </h1>
        {/* Version selector */}
        {versions && versions.length > 1 && (
          <select
            className="text-xs px-2 py-1 rounded border border-line-soft bg-surface text-ink"
            value={recordingId}
            onChange={(e) => navigate(`/builder/agents/${agentId}/recordings/${e.target.value}${ctxQuery}`)}
            aria-label={intl.formatMessage({ id: 'recording_versions.version_label', defaultMessage: 'Phiên bản' })}
          >
            {versions.map((v) => (
              <option key={v.id} value={v.id}>v{v.version} — {v.status}</option>
            ))}
          </select>
        )}
        <span className="text-xs px-2 py-0.5 rounded bg-surface-raised text-muted-foreground">
          v{recording.version}
        </span>
        <span className="text-xs px-2 py-0.5 rounded bg-status-ok-bg text-status-ok-ink">
          {recording.status}
        </span>
      </div>

      {/* Step list */}
      <div className="flex-1 overflow-y-auto border border-line-soft rounded-lg mb-4">
        <ul role="list" className="divide-y divide-line-soft">
          {steps.map((step, idx) => (
            <li key={step.seq} className="px-4 py-3">
              <div className="flex items-center gap-3">
                {getStepIcon(step, idx)}
                <span className="font-mono text-xs text-muted-foreground w-6">{step.seq}</span>
                <span className="text-xs font-medium text-ink px-1.5 py-0.5 rounded bg-surface-raised">{step.action}</span>
                <span className="flex-1 text-sm text-ink">{step.description_auto}</span>
                {step.sensitive && (
                  <span className="text-[11px] px-1.5 py-0.5 rounded bg-status-warn-bg text-status-warn-ink">
                    <FormattedMessage id="recording_review.sensitive" defaultMessage="Sensitive" />
                  </span>
                )}
                {step.selectors.length > 0 && (
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => setExpandedStep(expandedStep === step.seq ? null : step.seq)}
                    aria-label={intl.formatMessage({ id: 'recording_review.toggle_selectors', defaultMessage: 'Xem selectors' })}
                    className="h-6 w-6"
                  >
                    {expandedStep === step.seq ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                  </Button>
                )}
              </div>
              {expandedStep === step.seq && (
                <div className="mt-2 ml-10 space-y-1">
                  {step.selectors.map((sel, si) => (
                    <div key={si} className="text-xs text-muted-foreground font-mono">
                      {sel.strategy}: {sel.value}
                    </div>
                  ))}
                  <div className="text-xs text-muted-foreground">
                    <FormattedMessage id="recording_review.value_label" defaultMessage="Giá trị" />:{' '}
                    {step.sensitive ? '••••' : (step.value ?? '—')}
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>

      {/* Diff result */}
      {diffResult && (
        <div className="mb-4 p-4 border border-line-soft rounded-lg bg-surface-raised text-sm space-y-2">
          {diffResult.added.length === 0 && diffResult.removed.length === 0 && diffResult.changed.length === 0 ? (
            <p className="text-muted-foreground"><FormattedMessage id="recording_versions.no_diff" defaultMessage="Không có thay đổi" /></p>
          ) : (
            <>
              {diffResult.added.length > 0 && (
                <div>
                  <span className="font-medium text-status-ok"><FormattedMessage id="recording_versions.diff_added" defaultMessage="Thêm mới" /> ({diffResult.added.length})</span>
                  {diffResult.added.map((s, i) => <div key={i} className="ml-4 text-xs text-muted-foreground">{(s as Record<string, unknown>).action as string} — {((s as Record<string, unknown>).selectors as Array<{value: string}>)?.[0]?.value}</div>)}
                </div>
              )}
              {diffResult.removed.length > 0 && (
                <div>
                  <span className="font-medium text-status-err"><FormattedMessage id="recording_versions.diff_removed" defaultMessage="Đã xóa" /> ({diffResult.removed.length})</span>
                  {diffResult.removed.map((s, i) => <div key={i} className="ml-4 text-xs text-muted-foreground">{(s as Record<string, unknown>).action as string} — {((s as Record<string, unknown>).selectors as Array<{value: string}>)?.[0]?.value}</div>)}
                </div>
              )}
              {diffResult.changed.length > 0 && (
                <div>
                  <span className="font-medium text-ink"><FormattedMessage id="recording_versions.diff_changed" defaultMessage="Thay đổi" /> ({diffResult.changed.length})</span>
                  {diffResult.changed.map((c, i) => <div key={i} className="ml-4 text-xs text-muted-foreground">Step {c.seq}: {c.field} — {String(c.old)} → {String(c.new)}</div>)}
                </div>
              )}
            </>
          )}
        </div>
      )}

      {/* Test Run Result */}
      {testResult && (
        <div className="mb-4 p-4 border border-line-soft rounded-lg bg-surface-raised">
          <div className="flex items-center gap-3 mb-2">
            <span className={`text-sm font-medium ${testResult.status === 'running' ? 'text-status-info' : testResult.status === 'success' ? 'text-status-ok' : 'text-status-err'}`}>
              {testResult.status === 'running'
                ? <FormattedMessage id="recording_review.test_running" defaultMessage="Replay đang chạy..." />
                : testResult.status === 'success'
                  ? <FormattedMessage id="recording_review.test_success" defaultMessage="Replay thành công" />
                  : <FormattedMessage id="recording_review.test_failed" defaultMessage="Replay thất bại" />}
            </span>
            <span className="text-xs text-muted-foreground">
              {testResult.steps_completed ?? 0}/{testResult.total_steps ?? 0}
              {testResult.status !== 'running' && <>
                {' '}—{' '}
                <FormattedMessage id="recording_review.duration" defaultMessage="Thời gian: {ms}ms" values={{ ms: testResult.duration_ms }} />
              </>}
            </span>
          </div>
          {testResult.error && (
            <p className="text-xs text-status-err mb-2">{testResult.error}</p>
          )}
          {(testResult.screenshots?.length ?? 0) > 0 && testResult.failed_step_seq != null && (
            <div className="text-xs text-muted-foreground">
              <FormattedMessage id="recording_review.screenshot_available" defaultMessage="Screenshot tại bước {seq}" values={{ seq: testResult.failed_step_seq }} />
            </div>
          )}
          {(testResult.downloads?.length ?? 0) > 0 && (
            <div className="flex flex-col items-start gap-1.5 mt-2">
              <span className="text-xs text-muted-foreground">
                <FormattedMessage id="recording_review.downloads_label" defaultMessage="Tệp đã tải về" />
              </span>
              {testResult.downloads.map((dl, i) => (
                dl.download_url ? (
                  <Button key={i} asChild variant="outline" size="sm" className="w-fit">
                    <a href={api.testRunFileUrl(dl.download_url)} download={dl.filename}>
                      <Download className="h-4 w-4" />
                      <span>{dl.filename}</span>
                      <span className="text-muted-foreground font-normal">
                        {Math.round(dl.size_bytes / 1024)} KB
                      </span>
                    </a>
                  </Button>
                ) : (
                  <span key={i} className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                    <Download className="h-3.5 w-3.5" /> {dl.filename}
                    <span className="italic">
                      <FormattedMessage id="recording_review.download_not_stored" defaultMessage="(không lưu được)" />
                    </span>
                  </span>
                )
              ))}
            </div>
          )}
        </div>
      )}

      {/* Login session for Test Run — pick one to run a session-less recording (or
          override an expired bound session) authenticated. Empty = recording's own. */}
      {capturedSessions.length > 0 && (
        <div className="mb-4 p-4 border border-line-soft rounded-lg bg-surface-raised">
          <label htmlFor="rr-session" className="text-sm font-medium text-ink">
            <FormattedMessage id="recording_review.session_label" defaultMessage="Phiên đăng nhập để chạy thử" />
          </label>
          <p className="text-xs text-muted-foreground mt-1 mb-2">
            <FormattedMessage
              id="recording_review.session_hint"
              defaultMessage="Bản ghi cổng cần đăng nhập sẽ dùng phiên này để chạy thử. Để trống nếu bản ghi đã gắn phiên hợp lệ."
            />
          </p>
          <select
            id="rr-session"
            data-testid="test-run-session-select"
            className="w-full rounded-md border border-line-soft bg-surface px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-ring"
            value={pickedSessionId}
            onChange={(e) => setPickedSessionId(e.target.value)}
          >
            <option value="">
              {intl.formatMessage({ id: 'recording_review.session_default', defaultMessage: '— Dùng phiên đã gắn của bản ghi —' })}
            </option>
            {capturedSessions.map((s) => (
              <option key={s.key} value={s.key}>
                {(s.name || s.source_system || s.key) +
                  (s.expiry_unknown
                    ? intl.formatMessage({ id: 'sessions.expiryUnknownSuffix' })
                    : '')}
              </option>
            ))}
          </select>
        </div>
      )}

      {/* Dynamic params — supply runtime values (e.g. a date range) before Test Run */}
      {dynParams.length > 0 && (
        <div className="mb-4 p-4 border border-line-soft rounded-lg bg-surface-raised">
          <div className="text-sm font-medium text-ink mb-1">
            <FormattedMessage id="recording_review.params_title" defaultMessage="Tham số chạy thử" />
          </div>
          <p className="text-xs text-muted-foreground mb-3">
            <FormattedMessage
              id="recording_review.params_hint"
              defaultMessage="Bản ghi có tham số động (vd. khoảng ngày). Điền giá trị trước khi Test Run."
            />
          </p>
          <div className="grid gap-2">
            {dynParams.map((k) => (
              <label key={k} className="flex items-center gap-3 text-sm">
                <span className="w-32 shrink-0 font-mono text-xs text-muted-foreground">{k}</span>
                {isDateParam(k) ? (
                  <DatePicker
                    value={paramFor(k)}
                    onChange={(v) => setParamValues((p) => ({ ...p, [k]: v }))}
                    className="flex-1"
                    ariaLabel={k}
                  />
                ) : (
                  <input
                    className="flex-1 px-2 py-1.5 rounded border border-line-soft bg-surface text-ink text-sm"
                    value={paramFor(k)}
                    onChange={(e) => setParamValues((p) => ({ ...p, [k]: e.target.value }))}
                    placeholder={k}
                  />
                )}
              </label>
            ))}
          </div>
          {dateRangeViolations.length > 0 && (
            <p className="mt-3 text-xs text-status-err-text" role="alert" data-testid="recording-date-range-error">
              <FormattedMessage
                id="recording_review.invalid_date_range"
                defaultMessage="Ngày bắt đầu ({from}) không được lớn hơn ngày kết thúc ({to})."
                values={{ from: dateRangeViolations[0].fromKey, to: dateRangeViolations[0].toKey }}
              />
            </p>
          )}
        </div>
      )}

      {/* Action bar */}
      <div className="flex items-center gap-3 pt-3 border-t border-line-soft flex-wrap">
        <Button
          variant="outline"
          onClick={() => testRunMutation.mutate()}
          disabled={testRunMutation.isPending || dateRangeViolations.length > 0}
        >
          {testRunMutation.isPending ? (
            <>
              <RotateCw className="h-4 w-4 animate-spin" />
              <FormattedMessage id="recording_review.test_running" defaultMessage="Replay đang chạy..." />
            </>
          ) : (
            <>
              <Play className="h-4 w-4" />
              <FormattedMessage id="recording_review.test_run" defaultMessage="Test Run" />
            </>
          )}
        </Button>

        <Button
          onClick={() => activateMutation.mutate()}
          disabled={activateMutation.isPending}
        >
          <Zap className="h-4 w-4" />
          {fromTeams
            ? <FormattedMessage id="recording_review.finish_return_teams" defaultMessage="Hoàn tất & quay lại Đề xuất" />
            : <FormattedMessage id="recording_review.activate" defaultMessage="Kích hoạt" />}
        </Button>

        <Button
          variant="ghost"
          onClick={() => navigate(`/builder/agents/${agentId}/recording-studio${ctxQuery}`)}
        >
          <RotateCw className="h-4 w-4" />
          <FormattedMessage id="recording_review.rerecord" defaultMessage="Ghi lại" />
        </Button>

        <Button
          variant="outline"
          onClick={() => navigate(`/builder/agents/${agentId}/recordings/${recordingId}/edit${ctxQuery}`)}
        >
          <Pencil className="h-4 w-4" />
          <FormattedMessage id="recording_review.edit_steps" defaultMessage="Chỉnh sửa" />
        </Button>

        {/* Compare button */}
        {versions && versions.length > 1 && (
          <div className="flex items-center gap-2">
            <select
              className="text-xs px-2 py-1 rounded border border-line-soft bg-surface text-ink"
              value={compareToId || ''}
              onChange={(e) => setCompareToId(e.target.value || null)}
              aria-label={intl.formatMessage({ id: 'recording_versions.select_compare', defaultMessage: 'Chọn phiên bản để so sánh' })}
            >
              <option value="">{intl.formatMessage({ id: 'recording_versions.select_compare', defaultMessage: 'Chọn phiên bản để so sánh' })}</option>
              {versions.filter(v => v.id !== recordingId).map(v => (
                <option key={v.id} value={v.id}>v{v.version}</option>
              ))}
            </select>
            <Button
              variant="outline"
              size="sm"
              disabled={!compareToId || diffMutation.isPending}
              onClick={() => compareToId && diffMutation.mutate(compareToId)}
            >
              <GitCompare className="h-3.5 w-3.5" />
              <FormattedMessage id="recording_versions.compare_btn" defaultMessage="So sánh" />
            </Button>
          </div>
        )}

        {/* Rollback button */}
        {recording.status !== 'active' && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => rollbackMutation.mutate(recordingId!)}
            disabled={rollbackMutation.isPending}
          >
            <History className="h-3.5 w-3.5" />
            <FormattedMessage id="recording_versions.rollback_btn" defaultMessage="Khôi phục" />
          </Button>
        )}
      </div>
    </div>
  );
}
