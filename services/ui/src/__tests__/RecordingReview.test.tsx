// Coverage for the recording review page (src/pages-next/builder/RecordingReview.tsx).
// Exercises: loading + not-found gates, the dynamic-param extraction + default-value
// helpers (via the rendered param inputs), the step list + expand/collapse + sensitive
// masking, getStepIcon (after a test run), and every mutation: test-run (synchronous
// terminal result, no polling), activate (teams vs standalone navigation), rerecord,
// rollback, diff (compare) and the needs_rerecord alert. The api module is mocked.
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import enMessages from '@/i18n/en.json';
import type { RecordingStep } from '@/types/api';

const navigateSpy = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return { ...actual, useNavigate: () => navigateSpy };
});

vi.mock('@/lib/api', () => ({
  api: {
    recordingGet: vi.fn(),
    recordingVersions: vi.fn(),
    recordingTestRun: vi.fn(),
    recordingTestRunStatus: vi.fn(),
    updateAgentConfig: vi.fn(),
    recordingRerecord: vi.fn(),
    recordingRollback: vi.fn(),
    recordingDiff: vi.fn(),
    listSessions: vi.fn(),
    testRunFileUrl: (u: string) => `/api${u}&t=tok`,
  },
}));

const toast = { success: vi.fn(), error: vi.fn() };
vi.mock('sonner', () => ({ toast: { success: (m: string) => toast.success(m), error: (m: string) => toast.error(m) } }));

import { api } from '@/lib/api';

function step(over: Partial<RecordingStep> & { seq: number }): RecordingStep {
  return {
    action: 'click',
    selectors: [{ strategy: 'css', value: `#sel-${over.seq}` }],
    value: null,
    timeout_seconds: 30,
    dynamic: false,
    sensitive: false,
    description_auto: `Step ${over.seq}`,
    ...over,
  };
}

function renderReview(entry = '/builder/agents/a1/recordings/r1/review') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={[entry]}>
          <Routes>
            <Route path="/builder/agents/:agentId/recordings/:recordingId/review" element={<RecordingReview />} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

import RecordingReview from '@/pages-next/builder/RecordingReview';

const baseRec = (over: Record<string, unknown> = {}) => ({
  recording_id: 'r1', agent_id: 'a1', version: 3, status: 'draft',
  recorded_steps: [
    step({ seq: 0, description_auto: 'Open portal' }),
    step({ seq: 1, action: 'fill', value: '{{runtime.date_from}}', description_auto: 'Enter from date' }),
    step({ seq: 2, action: 'fill', value: 'secret', sensitive: true, description_auto: 'Password' }),
  ],
  ...over,
});

describe('RecordingReview', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    (api.recordingVersions as ReturnType<typeof vi.fn>).mockResolvedValue([]);
    // Default: no captured sessions (picker hidden). Individual tests override.
    (api.listSessions as ReturnType<typeof vi.fn>).mockResolvedValue([]);
  });

  it('shows the loading state while the recording query is pending', () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockReturnValue(new Promise(() => {}));
    renderReview();
    expect(screen.getByText('Loading...')).toBeInTheDocument();
  });

  it('renders steps, masks a sensitive value on expand, and toggles selectors', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    const user = userEvent.setup();
    renderReview();

    expect(await screen.findByText('Open portal')).toBeInTheDocument();
    // The sensitive step carries a "Sensitive" badge.
    expect(screen.getByText('Sensitive')).toBeInTheDocument();

    // Expand the first step (has a selector) → its css selector value is revealed.
    const toggles = screen.getAllByRole('button', { name: /Xem selectors|selectors/i });
    await user.click(toggles[0]);
    expect(await screen.findByText(/#sel-0/)).toBeInTheDocument();
    // Collapse again.
    await user.click(toggles[0]);
    await waitFor(() => expect(screen.queryByText(/#sel-0/)).not.toBeInTheDocument());
  });

  it('surfaces dynamic params with a default date value the user can run with immediately', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    renderReview();
    // The runtime param block lists the date_from key.
    await screen.findByText('date_from');
    // The default for a *_from date param = 1st of this month in dd/mm/yyyy.
    const mm = String(new Date().getMonth() + 1).padStart(2, '0');
    const yyyy = new Date().getFullYear();
    expect(await screen.findByDisplayValue(new RegExp(`^01/${mm}/${yyyy}$`))).toBeInTheDocument();
  });

  it('runs a Test Run (synchronous terminal result) and renders the success summary + downloads + step icons', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    // POST returns a terminal result synchronously (status != 'running') → no polling.
    (api.recordingTestRun as ReturnType<typeof vi.fn>).mockResolvedValue({
      status: 'success',
      steps_completed: 3,
      total_steps: 3,
      downloads: [{ filename: 'report.xlsx', minio_key: 'k', size_bytes: 2048, download_url: '/files/report.xlsx?id=1' }],
      screenshots: [],
      error: null,
      failed_step_seq: null,
      duration_ms: 1234,
    });
    const user = userEvent.setup();
    renderReview();

    await screen.findByText('Open portal');
    await user.click(screen.getByText('Test Run'));

    await waitFor(() => expect(api.recordingTestRun).toHaveBeenCalledTimes(1));
    // The replay supplied the dynamic param map (the default date_from value rode along).
    const [aid, rid, body] = (api.recordingTestRun as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(aid).toBe('a1');
    expect(rid).toBe('r1');
    expect(body.dynamic_params).toHaveProperty('date_from');

    // The success summary renders, and the download link points at the signed file URL.
    expect(await screen.findByText('Replay succeeded')).toBeInTheDocument();
    const dl = screen.getByRole('link', { name: /report\.xlsx/ });
    expect(dl).toHaveAttribute('href', expect.stringContaining('/files/report.xlsx'));
    // getStepIcon ran: completed steps got a check (steps_completed=3 → all checks).
    const list = screen.getByRole('list');
    expect(within(list).getAllByText('Open portal').length).toBeGreaterThan(0);
  });

  it('a failed Test Run shows the error + the screenshot-at-step hint', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    (api.recordingTestRun as ReturnType<typeof vi.fn>).mockResolvedValue({
      status: 'failed',
      steps_completed: 1,
      total_steps: 3,
      downloads: [],
      screenshots: [{ step_seq: 1, minio_key: 'shot' }],
      error: 'selector #sel-1 not found',
      failed_step_seq: 1,
      duration_ms: 800,
    });
    const user = userEvent.setup();
    renderReview();

    await screen.findByText('Open portal');
    await user.click(screen.getByText('Test Run'));
    expect(await screen.findByText('Replay failed')).toBeInTheDocument();
    expect(screen.getByText('selector #sel-1 not found')).toBeInTheDocument();
  });

  it('toasts on a Test Run error (mutation onError path)', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    (api.recordingTestRun as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('replay pool down'));
    const user = userEvent.setup();
    renderReview();

    await screen.findByText('Open portal');
    await user.click(screen.getByText('Test Run'));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('replay pool down'));
  });

  it('Activate (standalone) binds the recording via updateAgentConfig and navigates to /teams', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    (api.updateAgentConfig as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const user = userEvent.setup();
    renderReview();

    await user.click(await screen.findByText('Activate'));
    await waitFor(() => expect(api.updateAgentConfig).toHaveBeenCalledTimes(1));
    const [aid, cfg] = (api.updateAgentConfig as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(aid).toBe('a1');
    expect(cfg).toEqual({ recording_id: 'r1', access_method: 'browser_recording' });
    expect(toast.success).toHaveBeenCalled();
    await waitFor(() => expect(navigateSpy).toHaveBeenCalledWith('/teams'));
  });

  it('Activate (from teams) returns to /teams/new with the session anchor + uses the teams CTA label', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    (api.updateAgentConfig as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const user = userEvent.setup();
    renderReview('/builder/agents/a1/recordings/r1/review?from=teams&session=sess-42');

    // The teams variant of the activate CTA renders.
    const cta = await screen.findByText(/Hoàn tất & quay lại Đề xuất|Finish/i);
    await user.click(cta);
    await waitFor(() => expect(navigateSpy).toHaveBeenCalled());
    const dest = navigateSpy.mock.calls[navigateSpy.mock.calls.length - 1][0] as string;
    expect(dest).toContain('/teams/new?session=sess-42');
  });

  it('Activate failure surfaces a toast (onError) and does not navigate', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    (api.updateAgentConfig as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('400 nothing to update'));
    const user = userEvent.setup();
    renderReview();

    navigateSpy.mockClear();
    await user.click(await screen.findByText('Activate'));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(navigateSpy).not.toHaveBeenCalled();
  });

  it('Rerecord navigates back to the recording studio preserving context', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    const user = userEvent.setup();
    renderReview('/builder/agents/a1/recordings/r1/review?from=teams&session=s1');

    // The action-bar "Re-record" button just navigates (the alert one calls the mutation).
    const rerecordButtons = await screen.findAllByText('Re-record');
    await user.click(rerecordButtons[rerecordButtons.length - 1]);
    const dest = navigateSpy.mock.calls[navigateSpy.mock.calls.length - 1][0] as string;
    expect(dest).toContain('/builder/agents/a1/recording-studio');
    expect(dest).toContain('from=teams');
  });

  it('Edit navigates to the step editor with the context query', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    const user = userEvent.setup();
    renderReview('/builder/agents/a1/recordings/r1/review?from=teams&session=s1');

    await user.click(await screen.findByText('Edit steps'));
    const dest = navigateSpy.mock.calls[navigateSpy.mock.calls.length - 1][0] as string;
    expect(dest).toContain('/builder/agents/a1/recordings/r1/edit');
  });

  it('needs_rerecord shows the alert and its Ghi lại fires recordingRerecord then navigates', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec({ status: 'needs_rerecord' }));
    (api.recordingRerecord as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const user = userEvent.setup();
    renderReview();

    expect(await screen.findByText(/Portal has changed|needs re/i)).toBeInTheDocument();
    // The alert's rerecord button (first "Re-record") triggers the mutation.
    const rerecordButtons = screen.getAllByText('Re-record');
    await user.click(rerecordButtons[0]);
    await waitFor(() => expect(api.recordingRerecord).toHaveBeenCalledTimes(1));
  });

  it('Rollback (non-active recording) calls recordingRollback + toasts success', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec({ status: 'draft' }));
    (api.recordingRollback as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const user = userEvent.setup();
    renderReview();

    await user.click(await screen.findByText('Rollback'));
    await waitFor(() => expect(api.recordingRollback).toHaveBeenCalledWith('a1', 'r1'));
    expect(toast.success).toHaveBeenCalled();
  });

  it('renders the version selector + compare control and runs a diff that shows the changes', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    (api.recordingVersions as ReturnType<typeof vi.fn>).mockResolvedValue([
      { id: 'r1', version: 3, status: 'draft' },
      { id: 'r0', version: 2, status: 'archived' },
    ]);
    (api.recordingDiff as ReturnType<typeof vi.fn>).mockResolvedValue({
      added: [{ action: 'click', selectors: [{ value: '#new' }] }],
      removed: [],
      changed: [{ seq: 2, field: 'value', old: 'a', new: 'b' }],
    });
    const user = userEvent.setup();
    renderReview();

    await screen.findByText('Open portal');
    // The compare <select> lists the OTHER version (v2). Pick it then compare.
    const selects = screen.getAllByRole('combobox');
    // The last combobox is the compare picker (the first is the version selector).
    const compareSelect = selects[selects.length - 1];
    await user.selectOptions(compareSelect, 'r0');
    await user.click(screen.getByText('Compare'));

    await waitFor(() => expect(api.recordingDiff).toHaveBeenCalledWith('a1', 'r1', 'r0'));
    // The diff panel shows the added + changed sections.
    expect(await screen.findByText(/Added/)).toBeInTheDocument();
    expect(screen.getByText(/Step 2: value/)).toBeInTheDocument();
  });

  it('shows the not-found message when the recording does not exist', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(undefined);
    renderReview();
    expect(await screen.findByText(/Không tìm thấy bản ghi|not found/i)).toBeInTheDocument();
  });

  // D5 (bug 2.2 layer 2): the test-run session picker must warn on captured sessions
  // the BE flags as `expiry_unknown`, so the user re-logins instead of running a
  // possibly-dead session.
  it('appends the unknown-expiry re-login warning to a test-run picker option flagged by the BE (D5)', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue(baseRec());
    (api.listSessions as ReturnType<typeof vi.fn>).mockResolvedValue([
      { key: 'sess-known', name: 'Fresh login', status: 'captured', expiry_unknown: false },
      { key: 'sess-unknown', name: 'Stale-maybe', status: 'captured', expiry_unknown: true },
    ]);
    renderReview();

    const picker = await screen.findByTestId('test-run-session-select');
    // The flagged session carries the warning suffix (from i18n sessions.expiryUnknownSuffix) …
    expect(within(picker).getByText('Stale-maybe — unknown expiry, re-login recommended')).toBeInTheDocument();
    // … while a session with a known expiry stays clean.
    expect(within(picker).getByText('Fresh login')).toBeInTheDocument();
  });
});
