import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClientProvider, QueryClient } from '@tanstack/react-query';
import { IntlProvider } from 'react-intl';
import StepEditor from './StepEditor';

const FIXTURE = {
  recording_id: 'rec_test123',
  agent_id: 'agent_abc',
  version: 1,
  status: 'draft',
  recorded_steps: [
    { seq: 0, action: 'navigate', selectors: [], url: 'https://example.com', value: null, timeout_seconds: 30, dynamic: false, sensitive: false, description_auto: 'Navigate' },
    { seq: 1, action: 'input', selectors: [{ strategy: 'css', value: '#username' }], value: 'admin', timeout_seconds: 30, dynamic: false, sensitive: false, description_auto: 'Input username' },
    { seq: 2, action: 'click', selectors: [{ strategy: 'text', value: 'Submit' }], value: null, timeout_seconds: 30, dynamic: false, sensitive: false, description_auto: 'Click Submit' },
  ],
};

const mockRecordingGet = vi.fn();
const mockRecordingUpdate = vi.fn();
vi.mock('@/lib/api', () => ({
  api: {
    recordingGet: (...args: unknown[]) => mockRecordingGet(...args),
    recordingUpdate: (...args: unknown[]) => mockRecordingUpdate(...args),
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
        <MemoryRouter initialEntries={['/builder/agents/agent_abc/recordings/rec_test123/edit']}>
          <Routes>
            <Route path="/builder/agents/:agentId/recordings/:recordingId/edit" element={children} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

describe('StepEditor', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockRecordingGet.mockResolvedValue(FIXTURE);
    mockRecordingUpdate.mockResolvedValue({ ok: true, recording_id: 'rec_test123' });
  });

  it('renders steps from recording', async () => {
    render(<StepEditor />, { wrapper: Wrapper });
    await waitFor(() => expect(screen.getByText('navigate')).toBeInTheDocument());
    expect(screen.getByText('input')).toBeInTheDocument();
    expect(screen.getByText('click')).toBeInTheDocument();
  });

  it('deletes a step when trash button clicked', async () => {
    const user = userEvent.setup();
    render(<StepEditor />, { wrapper: Wrapper });
    await waitFor(() => expect(screen.getByText('navigate')).toBeInTheDocument());
    const deleteButtons = screen.getAllByLabelText('Xóa bước');
    await user.click(deleteButtons[0]);
    expect(screen.queryByText('navigate')).not.toBeInTheDocument();
  });

  it('saves and navigates back on save click', async () => {
    const user = userEvent.setup();
    render(<StepEditor />, { wrapper: Wrapper });
    await waitFor(() => expect(screen.getByText('navigate')).toBeInTheDocument());
    await user.click(screen.getByText('Lưu'));
    await waitFor(() => expect(mockRecordingUpdate).toHaveBeenCalledWith('agent_abc', 'rec_test123', expect.any(Object)));
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('/builder/agents/agent_abc/recordings/rec_test123/review'));
  });

  it('navigates back on cancel', async () => {
    const user = userEvent.setup();
    render(<StepEditor />, { wrapper: Wrapper });
    await waitFor(() => expect(screen.getByText('navigate')).toBeInTheDocument());
    await user.click(screen.getByText('Hủy'));
    expect(mockNavigate).toHaveBeenCalledWith('/builder/agents/agent_abc/recordings/rec_test123/review');
  });

  it('preserves the teams return context (?from=teams) on save', async () => {
    // R-27: editing steps inside the teach sub-flow must keep ?from=teams so the
    // subsequent review still routes back to Đề xuất on activate.
    function TeamsWrapper({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="vi" messages={{}}>
            <MemoryRouter initialEntries={['/builder/agents/agent_abc/recordings/rec_test123/edit?from=teams&session=sess_1']}>
              <Routes>
                <Route path="/builder/agents/:agentId/recordings/:recordingId/edit" element={children} />
              </Routes>
            </MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    const user = userEvent.setup();
    render(<StepEditor />, { wrapper: TeamsWrapper });
    await waitFor(() => expect(screen.getByText('navigate')).toBeInTheDocument());
    await user.click(screen.getByText('Lưu'));
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith(
      '/builder/agents/agent_abc/recordings/rec_test123/review?from=teams&session=sess_1',
    ));
  });

  it('toggles dynamic checkbox', async () => {
    const user = userEvent.setup();
    render(<StepEditor />, { wrapper: Wrapper });
    await waitFor(() => expect(screen.getByText('navigate')).toBeInTheDocument());
    const checkboxes = screen.getAllByRole('checkbox');
    await user.click(checkboxes[1]); // second step (input)
    // After toggle, save should include dynamic=true
    await user.click(screen.getByText('Lưu'));
    await waitFor(() => {
      const call = mockRecordingUpdate.mock.calls[0];
      const steps = call[2].recorded_steps;
      expect(steps[1].dynamic).toBe(true);
    });
  });
});
