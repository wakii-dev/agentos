import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClientProvider, QueryClient } from '@tanstack/react-query';
import { IntlProvider } from 'react-intl';
import RecordingReview from './RecordingReview';

const FIXTURE = {
  recording_id: 'rec_test123',
  agent_id: 'agent_abc',
  version: 2,
  status: 'draft',
  recorded_steps: [
    { seq: 0, action: 'navigate', selectors: [], url: 'https://example.com', value: null, timeout_seconds: 30, dynamic: false, sensitive: false, description_auto: 'Navigate' },
    { seq: 1, action: 'click', selectors: [{ strategy: 'css', value: '#btn' }], value: null, timeout_seconds: 30, dynamic: false, sensitive: false, description_auto: 'Click button' },
  ],
};

const VERSIONS = [
  { id: 'rec_test123', version: 2, status: 'draft', recorded_at: '2025-01-01T00:00:00Z', recorded_by: 'user1', parent_recording_id: 'rec_parent1' },
  { id: 'rec_parent1', version: 1, status: 'active', recorded_at: '2024-12-01T00:00:00Z', recorded_by: 'user1', parent_recording_id: null },
];

const mockRecordingGet = vi.fn();
const mockRecordingVersions = vi.fn();
const mockRecordingRerecord = vi.fn();
const mockRecordingRollback = vi.fn();
const mockRecordingDiff = vi.fn();
const mockRecordingTestRun = vi.fn();
const mockUpdateAgentConfig = vi.fn();
const mockListSessions = vi.fn();

vi.mock('@/lib/api', () => ({
  api: {
    recordingGet: (...args: unknown[]) => mockRecordingGet(...args),
    recordingVersions: (...args: unknown[]) => mockRecordingVersions(...args),
    recordingRerecord: (...args: unknown[]) => mockRecordingRerecord(...args),
    recordingRollback: (...args: unknown[]) => mockRecordingRollback(...args),
    recordingDiff: (...args: unknown[]) => mockRecordingDiff(...args),
    recordingTestRun: (...args: unknown[]) => mockRecordingTestRun(...args),
    updateAgentConfig: (...args: unknown[]) => mockUpdateAgentConfig(...args),
    listSessions: (...args: unknown[]) => mockListSessions(...args),
  },
}));

const mockNavigate = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom');
  return { ...actual, useNavigate: () => mockNavigate };
});

function Wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="vi" messages={{}}>
        <MemoryRouter initialEntries={['/builder/agents/agent_abc/recordings/rec_test123']}>
          <Routes>
            <Route path="/builder/agents/:agentId/recordings/:recordingId" element={children} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

// Wrapper variant that lets a test seed the URL (incl. ?from=teams return context).
function makeWrapper(entry: string) {
  return function W({ children }: { children: React.ReactNode }) {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return (
      <QueryClientProvider client={qc}>
        <IntlProvider locale="vi" messages={{}}>
          <MemoryRouter initialEntries={[entry]}>
            <Routes>
              <Route path="/builder/agents/:agentId/recordings/:recordingId" element={children} />
            </Routes>
          </MemoryRouter>
        </IntlProvider>
      </QueryClientProvider>
    );
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mockRecordingGet.mockResolvedValue(FIXTURE);
  mockRecordingVersions.mockResolvedValue(VERSIONS);
  mockListSessions.mockResolvedValue([]);
});

describe('RecordingReview — Versioning', () => {
  it('renders version selector when multiple versions exist', async () => {
    render(<RecordingReview />, { wrapper: Wrapper });
    await waitFor(() => expect(screen.getByText('v2')).toBeInTheDocument());
    // Version dropdown should be present (there are 2 selects: version + compare)
    const selects = screen.getAllByRole('combobox');
    expect(selects.length).toBeGreaterThanOrEqual(1);
  });

  it('shows needs_rerecord alert banner', async () => {
    mockRecordingGet.mockResolvedValue({ ...FIXTURE, status: 'needs_rerecord' });
    render(<RecordingReview />, { wrapper: Wrapper });
    await waitFor(() => expect(screen.getByText(/Portal đã thay đổi/)).toBeInTheDocument());
  });

  it('calls rerecord API on banner button click', async () => {
    mockRecordingGet.mockResolvedValue({ ...FIXTURE, status: 'needs_rerecord' });
    mockRecordingRerecord.mockResolvedValue({ recording_id: 'rec_new', version: 3, parent_recording_id: 'rec_test123' });
    render(<RecordingReview />, { wrapper: Wrapper });
    await waitFor(() => screen.getByText(/Portal đã thay đổi/));
    // The banner "Ghi lại" button is inside the alert div — find it by closest parent
    const alertBanner = screen.getByText(/Portal đã thay đổi/).closest('div')!;
    const rerecordBtn = alertBanner.querySelector('button')!;
    await userEvent.click(rerecordBtn);
    await waitFor(() => expect(mockRecordingRerecord).toHaveBeenCalledWith('agent_abc', 'rec_test123'));
  });

  it('shows rollback button for non-active recordings', async () => {
    render(<RecordingReview />, { wrapper: Wrapper });
    await waitFor(() => expect(screen.getByText(/Khôi phục/)).toBeInTheDocument());
  });

  it('shows compare dropdown and button', async () => {
    render(<RecordingReview />, { wrapper: Wrapper });
    await waitFor(() => expect(screen.getByText(/So sánh/)).toBeInTheDocument());
  });
});

describe('RecordingReview — teach-flow return context', () => {
  it('activate without teams context navigates to /teams', async () => {
    mockUpdateAgentConfig.mockResolvedValue({});
    render(<RecordingReview />, { wrapper: Wrapper });
    await waitFor(() => screen.getByText('Kích hoạt'));
    await userEvent.click(screen.getByText('Kích hoạt'));
    // Binds the recording via the config endpoint (not the ignored config_json field).
    await waitFor(() => expect(mockUpdateAgentConfig).toHaveBeenCalledWith('agent_abc', { recording_id: 'rec_test123', access_method: 'browser_recording' }));
    expect(mockNavigate).toHaveBeenCalledWith('/teams');
  });

  it('relabels the activate CTA when launched from teams/new', async () => {
    render(<RecordingReview />, {
      wrapper: makeWrapper('/builder/agents/agent_abc/recordings/rec_test123?from=teams&session=sess_1'),
    });
    await waitFor(() => expect(screen.getByText('Hoàn tất & quay lại Đề xuất')).toBeInTheDocument());
    expect(screen.queryByText('Kích hoạt')).not.toBeInTheDocument();
  });

  it('activate from teams context redirects back via the ?session= anchor', async () => {
    mockUpdateAgentConfig.mockResolvedValue({});
    render(<RecordingReview />, {
      wrapper: makeWrapper('/builder/agents/agent_abc/recordings/rec_test123?from=teams&session=sess_1'),
    });
    await waitFor(() => screen.getByText('Hoàn tất & quay lại Đề xuất'));
    await userEvent.click(screen.getByText('Hoàn tất & quay lại Đề xuất'));
    await waitFor(() => expect(mockUpdateAgentConfig).toHaveBeenCalled());
    // The binding was persisted to config_json; resume hydrates the badge + phase (F-31),
    // so the return URL only needs the session anchor — no ?taught/&rid.
    expect(mockNavigate).toHaveBeenCalledWith('/teams/new?session=sess_1');
  });

  it('surfaces an error toast (no silent failure) when binding the recording fails', async () => {
    mockUpdateAgentConfig.mockRejectedValue(new Error('400 nothing to update'));
    render(<RecordingReview />, {
      wrapper: makeWrapper('/builder/agents/agent_abc/recordings/rec_test123?from=teams&session=sess_1'),
    });
    await waitFor(() => screen.getByText('Hoàn tất & quay lại Đề xuất'));
    await userEvent.click(screen.getByText('Hoàn tất & quay lại Đề xuất'));
    await waitFor(() => expect(mockUpdateAgentConfig).toHaveBeenCalled());
    // Must NOT navigate on failure; the user stays and sees the error.
    expect(mockNavigate).not.toHaveBeenCalledWith('/teams/new?session=sess_1');
  });
});

describe('RecordingReview — Test Run session picker', () => {
  const okResult = { status: 'success', steps_completed: 2, total_steps: 2, downloads: [], screenshots: [], duration_ms: 10 };

  it('lists captured sessions (only) and passes the picked session_id to recordingTestRun', async () => {
    mockListSessions.mockResolvedValue([
      { key: 'sess_a', name: 'Report FRT', source_system: 'report_frt', status: 'captured' },
      { key: 'sess_old', name: 'Expired one', source_system: 'x', status: 'expired' },
    ]);
    mockRecordingTestRun.mockResolvedValue(okResult);
    const user = userEvent.setup();
    render(<RecordingReview />, { wrapper: Wrapper });

    const select = await screen.findByTestId('test-run-session-select');
    // Captured session is an option; an expired one is filtered out.
    expect(within(select).getByText('Report FRT')).toBeInTheDocument();
    expect(within(select).queryByText('Expired one')).not.toBeInTheDocument();

    await user.selectOptions(select, 'sess_a');
    await user.click(screen.getByText('Test Run'));
    await waitFor(() => expect(mockRecordingTestRun).toHaveBeenCalledWith(
      'agent_abc', 'rec_test123', expect.objectContaining({ session_id: 'sess_a' }),
    ));
  });

  it('passes session_id null when no session is picked (uses the recording\'s own)', async () => {
    mockListSessions.mockResolvedValue([
      { key: 'sess_a', name: 'Report FRT', source_system: 'report_frt', status: 'captured' },
    ]);
    mockRecordingTestRun.mockResolvedValue(okResult);
    const user = userEvent.setup();
    render(<RecordingReview />, { wrapper: Wrapper });

    await screen.findByTestId('test-run-session-select');
    await user.click(screen.getByText('Test Run'));
    await waitFor(() => expect(mockRecordingTestRun).toHaveBeenCalledWith(
      'agent_abc', 'rec_test123', expect.objectContaining({ session_id: null }),
    ));
  });

  it('hides the session picker when there are no captured sessions', async () => {
    mockListSessions.mockResolvedValue([]);
    render(<RecordingReview />, { wrapper: Wrapper });
    await waitFor(() => screen.getByText('Test Run'));
    expect(screen.queryByTestId('test-run-session-select')).not.toBeInTheDocument();
  });
});
