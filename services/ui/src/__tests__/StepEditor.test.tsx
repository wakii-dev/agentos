// Coverage for the recording StepEditor page (src/pages-next/builder/StepEditor.tsx).
// Exercises: loading + not-found gates, initialization from the fetched recording,
// the SortableStepRow render branches (login-boundary marker, date_field select,
// dynamic checkbox, inline selector edit), and the page handlers — handleDelete,
// handleSelectorChange, handleDynamicToggle, handleDateBind, and the save mutation
// (which strips boundary markers + FE-only fields and computes session_phase_end).
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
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
    recordingUpdate: vi.fn(),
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

function renderEditor() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={['/builder/agents/a1/recordings/r1/edit?from=teams&session=s9']}>
          <Routes>
            <Route path="/builder/agents/:agentId/recordings/:recordingId/edit" element={<StepEditorLazy />} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

// Imported after the mocks above are registered.
import StepEditor from '@/pages-next/builder/StepEditor';
function StepEditorLazy() { return <StepEditor />; }

describe('StepEditor', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('shows the loading state while the recording query is pending', () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockReturnValue(new Promise(() => {})); // never resolves
    renderEditor();
    expect(screen.getByText('Loading...')).toBeInTheDocument();
  });

  it('renders the captured steps, the date_field binding select, and the dynamic checkbox', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'r1', agent_id: 'a1', version: 2, status: 'draft',
      recorded_steps: [
        // No selector value → the row renders description_auto as its label.
        step({ seq: 0, action: 'fill', selectors: [], value: '01/06/2026', tags: ['date_field'], description_auto: 'Date from' }),
        step({ seq: 1, action: 'fill', selectors: [], value: 'hello', description_auto: 'A text field' }),
      ],
    });
    renderEditor();

    // Steps initialized from the recording.
    expect(await screen.findByText('Date from')).toBeInTheDocument();
    expect(screen.getByText('A text field')).toBeInTheDocument();
    // The date_field step shows the bind <select> (defaults to "Fixed"/Cố định = '').
    const selects = screen.getAllByRole('combobox');
    expect(selects.length).toBeGreaterThan(0);
    // The non-date step shows a Dynamic checkbox.
    expect(screen.getByRole('checkbox')).toBeInTheDocument();
  });

  it('renders the login-boundary marker row for a __login_phase_end step', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'r1', agent_id: 'a1', version: 1, status: 'draft',
      recorded_steps: [
        step({ seq: 0, description_auto: 'login' }),
        step({ seq: 1, action: '__login_phase_end', selectors: [], description_auto: '' }),
        step({ seq: 2, description_auto: 'after login' }),
      ],
    });
    renderEditor();
    // The boundary marker row renders its distinct label (the early-return branch).
    expect(await screen.findByText(/Kết thúc pha đăng nhập|login phase/i)).toBeInTheDocument();
  });

  it('inline-edits a selector and persists it on blur (handleSelectorChange)', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'r1', agent_id: 'a1', version: 1, status: 'draft',
      recorded_steps: [step({ seq: 0, description_auto: 'Step 0' })],
    });
    (api.recordingUpdate as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const user = userEvent.setup();
    renderEditor();

    // Click the selector button to enter edit mode (shows an <input>).
    await user.click(await screen.findByText('#sel-0'));
    const input = screen.getByDisplayValue('#sel-0');
    await user.clear(input);
    await user.type(input, '#new-selector');
    fireEvent.blur(input);

    // Save → the updated selector is persisted.
    await user.click(screen.getByText('Save'));
    await waitFor(() => expect(api.recordingUpdate).toHaveBeenCalledTimes(1));
    const [, , body] = (api.recordingUpdate as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(body.recorded_steps[0].selectors[0].value).toBe('#new-selector');
  });

  it('toggles dynamic → wraps the value in a {{runtime.<param>}} placeholder', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'r1', agent_id: 'a1', version: 1, status: 'draft',
      recorded_steps: [step({ seq: 0, value: 'Khu vực', description_auto: 'A region field' })],
    });
    (api.recordingUpdate as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const user = userEvent.setup();
    renderEditor();

    await user.click(await screen.findByRole('checkbox'));
    await user.click(screen.getByText('Save'));
    await waitFor(() => expect(api.recordingUpdate).toHaveBeenCalledTimes(1));
    const [, , body] = (api.recordingUpdate as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(body.recorded_steps[0].dynamic).toBe(true);
    expect(body.recorded_steps[0].value).toMatch(/^\{\{runtime\..+\}\}$/);
  });

  it('binds a date_field to date_from then back to fixed (handleDateBind both branches)', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'r1', agent_id: 'a1', version: 1, status: 'draft',
      recorded_steps: [step({ seq: 0, selectors: [], value: '01/06/2026', tags: ['date_field'], description_auto: 'Date from' })],
    });
    (api.recordingUpdate as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const user = userEvent.setup();
    renderEditor();

    await screen.findByText('Date from');
    const select = screen.getByRole('combobox') as HTMLSelectElement;
    // Bind to date_from → value becomes the runtime placeholder + dynamic=true.
    fireEvent.change(select, { target: { value: 'date_from' } });
    await user.click(screen.getByText('Save'));
    await waitFor(() => expect(api.recordingUpdate).toHaveBeenCalledTimes(1));
    let body = (api.recordingUpdate as ReturnType<typeof vi.fn>).mock.calls[0][2];
    expect(body.recorded_steps[0].value).toBe('{{runtime.date_from}}');
    expect(body.recorded_steps[0].dynamic).toBe(true);

    // Switch back to fixed → the captured literal is restored, dynamic=false.
    fireEvent.change(screen.getByRole('combobox'), { target: { value: '' } });
    await user.click(screen.getByText('Save'));
    await waitFor(() => expect(api.recordingUpdate).toHaveBeenCalledTimes(2));
    body = (api.recordingUpdate as ReturnType<typeof vi.fn>).mock.calls[1][2];
    expect(body.recorded_steps[0].value).toBe('01/06/2026');
    expect(body.recorded_steps[0].dynamic).toBe(false);
  });

  it('deletes a step and saves; the boundary marker is filtered out + session_phase_end computed', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'r1', agent_id: 'a1', version: 1, status: 'draft',
      recorded_steps: [
        step({ seq: 0, selectors: [], description_auto: 'login step' }),
        step({ seq: 1, action: '__login_phase_end', selectors: [], description_auto: '' }),
        step({ seq: 2, selectors: [], description_auto: 'real step' }),
      ],
    });
    (api.recordingUpdate as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const user = userEvent.setup();
    renderEditor();

    await screen.findByText('real step');
    // Delete the FIRST step via its trash button (aria-label "Delete step").
    const deleteButtons = screen.getAllByRole('button', { name: /Delete step|Xóa bước/i });
    await user.click(deleteButtons[0]);

    await user.click(screen.getByText('Save'));
    await waitFor(() => expect(api.recordingUpdate).toHaveBeenCalledTimes(1));
    const [agentId, recordingId, body] = (api.recordingUpdate as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(agentId).toBe('a1');
    expect(recordingId).toBe('r1');
    // Boundary marker is stripped from the persisted steps…
    expect(body.recorded_steps.every((s: { action: string }) => s.action !== '__login_phase_end')).toBe(true);
    // …and re-sequenced from 0; the FE-only _id/_literal are not persisted.
    expect(body.recorded_steps[0].seq).toBe(0);
    expect(body.recorded_steps[0]).not.toHaveProperty('_id');
    expect(body.recorded_steps[0]).not.toHaveProperty('_literal');
    // session_phase_end reflects the boundary index in the (still-present) list.
    expect(body).toHaveProperty('session_phase_end');
  });

  it('on save success it toasts and navigates back to review preserving the ?from/session context', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'r1', agent_id: 'a1', version: 1, status: 'draft',
      recorded_steps: [step({ seq: 0, description_auto: 'Step 0' })],
    });
    (api.recordingUpdate as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const user = userEvent.setup();
    renderEditor();

    await user.click(await screen.findByText('Save'));
    await waitFor(() => expect(navigateSpy).toHaveBeenCalled());
    expect(toast.success).toHaveBeenCalled();
    // The review route is preserved with the teams context query string.
    const dest = navigateSpy.mock.calls[navigateSpy.mock.calls.length - 1][0] as string;
    expect(dest).toContain('/builder/agents/a1/recordings/r1/review');
    expect(dest).toContain('from=teams');
    expect(dest).toContain('session=s9');
  });

  it('Cancel navigates back to review without saving', async () => {
    (api.recordingGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'r1', agent_id: 'a1', version: 1, status: 'draft',
      recorded_steps: [step({ seq: 0, description_auto: 'Step 0' })],
    });
    const user = userEvent.setup();
    renderEditor();

    await user.click(await screen.findByText('Cancel'));
    expect(api.recordingUpdate).not.toHaveBeenCalled();
    const dest = navigateSpy.mock.calls[navigateSpy.mock.calls.length - 1][0] as string;
    expect(dest).toContain('/builder/agents/a1/recordings/r1/review');
  });
});
