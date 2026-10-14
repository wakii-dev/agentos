// Coverage for the live recording studio (src/pages-next/builder/RecordingStudio.tsx).
// Exercises: the init view (URL input gates the start button), startRecording (opens a
// WebSocket, transitions init → connecting → connected), the WS onmessage 'step' +
// 'select_open' handlers, the select overlay click (sendInput + dismiss), onclose with
// the 4010 state-loss code (re-record banner), stop + discard (api calls + navigation),
// the captured-sessions reuse picker, and the in-flight double-fire guard. A fake
// WebSocket captures the instance so handlers can be driven deterministically.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, fireEvent, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClientProvider, QueryClient } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

const navigateSpy = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return { ...actual, useNavigate: () => navigateSpy };
});

vi.mock('@/lib/api', () => ({
  api: {
    recordingStart: vi.fn(),
    recordingStop: vi.fn(),
    recordingDiscard: vi.fn(),
    listSessions: vi.fn(),
    portalCatalog: vi.fn(),
  },
}));

import { api } from '@/lib/api';

// ── Fake WebSocket ──────────────────────────────────────────────────────────
// Captures the most-recently-constructed instance so a test can drive its
// onopen/onmessage/onclose callbacks. readyState defaults to OPEN so sendInput
// forwards messages.
class FakeWS {
  static last: FakeWS | null = null;
  static OPEN = 1;
  url: string;
  binaryType = '';
  readyState = 1; // OPEN
  onopen: (() => void) | null = null;
  onclose: ((e: { code?: number }) => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((e: { data: unknown }) => void) | null = null;
  sent: string[] = [];
  closed = false;
  constructor(url: string) { this.url = url; FakeWS.last = this; }
  send(data: string) { this.sent.push(data); }
  close() { this.closed = true; }
}

function renderStudio(entry = '/builder/agents/a1/recording-studio') {
  // RecordingStudio mounts AddPortalForm (captured-sessions reuse picker), which calls
  // useQueryClient() — so a QueryClientProvider must wrap the tree, as in AddPortalForm.test.tsx.
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={[entry]}>
          <Routes>
            <Route path="/builder/agents/:agentId/recording-studio" element={<RecordingStudio />} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

import RecordingStudio from '@/pages-next/builder/RecordingStudio';

const START_BTN = 'Bắt đầu ghi'; // recording_studio.start.button (no EN override → VN default)

describe('RecordingStudio', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    FakeWS.last = null;
    vi.stubGlobal('WebSocket', FakeWS as unknown as typeof WebSocket);
    // Image + object-URL used by the binary-frame branch (not exercised, but stub so
    // any stray construction is harmless).
    vi.stubGlobal('Image', class { onload: (() => void) | null = null; set src(_v: string) {} } as unknown);
    (api.listSessions as ReturnType<typeof vi.fn>).mockResolvedValue([]);
    (api.portalCatalog as ReturnType<typeof vi.fn>).mockResolvedValue([]);
    // Default-resolve the lifecycle calls so the unmount-cleanup discard (best-effort)
    // and any stop/discard always have a thenable to .catch() on.
    (api.recordingDiscard as ReturnType<typeof vi.fn>).mockResolvedValue({});
    (api.recordingStop as ReturnType<typeof vi.fn>).mockResolvedValue({});
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders the init view with the start button disabled until a URL is entered', async () => {
    renderStudio();
    const start = await screen.findByText(START_BTN);
    const startBtn = start.closest('button')!;
    expect(startBtn).toBeDisabled();

    const url = screen.getByPlaceholderText('https://portal.alepay.vn/login');
    await userEvent.setup().type(url, 'https://portal.example.com');
    expect(startBtn).not.toBeDisabled();
  });

  it('starts a recording: calls recordingStart, opens a WS, and reaches the connected state', async () => {
    (api.recordingStart as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'rec-9', session_id: 'sid', ws_url: '/v1/agents/a1/recordings/rec-9/stream',
    });
    const user = userEvent.setup();
    renderStudio();

    await user.type(await screen.findByPlaceholderText('https://portal.alepay.vn/login'), 'https://portal.example.com');
    await user.click(screen.getByText(START_BTN));

    await waitFor(() => expect(api.recordingStart).toHaveBeenCalledTimes(1));
    expect((api.recordingStart as ReturnType<typeof vi.fn>).mock.calls[0][1]).toMatchObject({
      target_url: 'https://portal.example.com',
    });
    // The WS was constructed with the resolved ws_url + a token query param.
    await waitFor(() => expect(FakeWS.last).not.toBeNull());
    expect(FakeWS.last!.url).toContain('/v1/agents/a1/recordings/rec-9/stream');
    expect(FakeWS.last!.url).toContain('token=');

    // While connecting, the loading overlay shows; firing onopen → connected/recording.
    expect(screen.getByTestId('recording-connecting')).toBeInTheDocument();
    fireEvent(window, new Event('noop')); // no-op to flush
    FakeWS.last!.onopen?.();
    await waitFor(() => expect(screen.getByText('Recording...')).toBeInTheDocument());
  });

  it('renders recorded steps + a select overlay from WS messages, and clicking an option forwards it', async () => {
    (api.recordingStart as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'rec-9', session_id: 'sid', ws_url: 'ws://host/stream',
    });
    const user = userEvent.setup();
    renderStudio();

    await user.type(await screen.findByPlaceholderText('https://portal.alepay.vn/login'), 'https://x.com');
    await user.click(screen.getByText(START_BTN));
    await waitFor(() => expect(FakeWS.last).not.toBeNull());
    const ws = FakeWS.last!;
    ws.onopen?.();

    // A 'step' message appends to the recorded-step list.
    ws.onmessage?.({ data: JSON.stringify({ type: 'step', step: { seq: 1, action: 'click', selectors: [], value: null, timeout_seconds: 30, dynamic: false, sensitive: true, description_auto: 'Clicked Login' } }) });
    expect(await screen.findByText('Clicked Login')).toBeInTheDocument();
    // The sensitive badge shows for the captured step.
    expect(screen.getByText('Sensitive')).toBeInTheDocument();

    // A 'select_open' message renders the clickable overlay.
    ws.onmessage?.({ data: JSON.stringify({ type: 'select_open', rect: { x: 10, y: 20, width: 100, height: 20 }, options: [{ value: 'hn', label: 'Hà Nội', selected: false }, { value: 'hcm', label: 'HCM', selected: true }] }) });
    const overlay = await screen.findByTestId('select-overlay');
    expect(overlay).toBeInTheDocument();

    // Clicking an option forwards a select_option message and dismisses the overlay.
    await user.click(screen.getByRole('option', { name: 'Hà Nội' }));
    expect(ws.sent.some((m) => m.includes('select_option') && m.includes('hn'))).toBe(true);
    await waitFor(() => expect(screen.queryByTestId('select-overlay')).not.toBeInTheDocument());
  });

  it('shows the state-loss banner when the WS closes with the 4010 code', async () => {
    (api.recordingStart as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'rec-9', session_id: 'sid', ws_url: 'ws://host/stream',
    });
    const user = userEvent.setup();
    renderStudio();

    await user.type(await screen.findByPlaceholderText('https://portal.alepay.vn/login'), 'https://x.com');
    await user.click(screen.getByText(START_BTN));
    await waitFor(() => expect(FakeWS.last).not.toBeNull());
    FakeWS.last!.onopen?.();

    // BE closes with 4010 (api restart wiped the recording) → re-record banner appears.
    FakeWS.last!.onclose?.({ code: 4010 });
    expect(await screen.findByTestId('recording-lost-banner')).toBeInTheDocument();
  });

  it('a normal WS close (no 4010) does NOT show the lost banner', async () => {
    (api.recordingStart as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'rec-9', session_id: 'sid', ws_url: 'ws://host/stream',
    });
    const user = userEvent.setup();
    renderStudio();

    await user.type(await screen.findByPlaceholderText('https://portal.alepay.vn/login'), 'https://x.com');
    await user.click(screen.getByText(START_BTN));
    await waitFor(() => expect(FakeWS.last).not.toBeNull());
    FakeWS.last!.onopen?.();
    FakeWS.last!.onclose?.({ code: 1000 });
    await waitFor(() => expect(screen.getByText('Stopped')).toBeInTheDocument());
    expect(screen.queryByTestId('recording-lost-banner')).not.toBeInTheDocument();
  });

  it('Stop saves the recording (api.recordingStop) and navigates to review', async () => {
    (api.recordingStart as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'rec-9', session_id: 'sid', ws_url: 'ws://host/stream',
    });
    (api.recordingStop as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const user = userEvent.setup();
    renderStudio('/builder/agents/a1/recording-studio?from=teams&session=s1');

    await user.type(await screen.findByPlaceholderText('https://portal.alepay.vn/login'), 'https://x.com');
    await user.click(screen.getByText(START_BTN));
    await waitFor(() => expect(FakeWS.last).not.toBeNull());
    FakeWS.last!.onopen?.();
    await waitFor(() => expect(screen.getByText('Recording...')).toBeInTheDocument());

    await user.click(screen.getByLabelText('Stop recording'));
    await waitFor(() => expect(api.recordingStop).toHaveBeenCalledWith('a1', 'rec-9'));
    const dest = navigateSpy.mock.calls[navigateSpy.mock.calls.length - 1][0] as string;
    expect(dest).toContain('/builder/agents/a1/recordings/rec-9/review');
    expect(dest).toContain('from=teams');
  });

  it('Discard abandons the recording (api.recordingDiscard) and navigates back to Đề xuất (teams)', async () => {
    (api.recordingStart as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'rec-9', session_id: 'sid', ws_url: 'ws://host/stream',
    });
    (api.recordingDiscard as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const user = userEvent.setup();
    renderStudio('/builder/agents/a1/recording-studio?from=teams&session=sess-3');

    await user.type(await screen.findByPlaceholderText('https://portal.alepay.vn/login'), 'https://x.com');
    await user.click(screen.getByText(START_BTN));
    await waitFor(() => expect(FakeWS.last).not.toBeNull());
    FakeWS.last!.onopen?.();
    await waitFor(() => expect(screen.getByText('Recording...')).toBeInTheDocument());

    await user.click(screen.getByLabelText('Discard recording'));
    await waitFor(() => expect(api.recordingDiscard).toHaveBeenCalledWith('a1', 'rec-9'));
    const dest = navigateSpy.mock.calls[navigateSpy.mock.calls.length - 1][0] as string;
    expect(dest).toContain('/teams/new?session=sess-3');
  });

  it('forwards canvas pointer/keyboard/paste interactions over the WS (scale + sendInput)', async () => {
    (api.recordingStart as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'rec-9', session_id: 'sid', ws_url: 'ws://host/stream',
    });
    const user = userEvent.setup();
    const { container } = renderStudio();

    await user.type(await screen.findByPlaceholderText('https://portal.alepay.vn/login'), 'https://x.com');
    await user.click(screen.getByText(START_BTN));
    await waitFor(() => expect(FakeWS.last).not.toBeNull());
    const ws = FakeWS.last!;
    ws.onopen?.();
    await waitFor(() => expect(screen.getByText('Recording...')).toBeInTheDocument());

    const canvas = container.querySelector('canvas')!;
    // Click → a {type:'click', x, y} message (scale uses getBoundingClientRect).
    fireEvent.mouseDown(canvas, { clientX: 100, clientY: 50 });
    expect(ws.sent.some((m) => m.includes('"type":"click"'))).toBe(true);
    // Mouse move → a mousemove message.
    fireEvent.mouseMove(canvas, { clientX: 120, clientY: 60 });
    expect(ws.sent.some((m) => m.includes('"type":"mousemove"'))).toBe(true);
    // Key press (non-paste shortcut) → a keydown message carrying the key.
    fireEvent.keyDown(canvas, { key: 'a' });
    expect(ws.sent.some((m) => m.includes('"type":"keydown"') && m.includes('"key":"a"'))).toBe(true);
    // Ctrl+V is NOT forwarded as a keydown (it lets onPaste fire instead).
    const before = ws.sent.length;
    fireEvent.keyDown(canvas, { key: 'v', ctrlKey: true });
    expect(ws.sent.length).toBe(before);
    // Paste → a paste message with the clipboard text.
    fireEvent.paste(canvas, { clipboardData: { getData: () => 'pasted-text' } });
    expect(ws.sent.some((m) => m.includes('"type":"paste"') && m.includes('pasted-text'))).toBe(true);
  });

  it('a canvas click while a select overlay is open dismisses it instead of forwarding a click', async () => {
    (api.recordingStart as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'rec-9', session_id: 'sid', ws_url: 'ws://host/stream',
    });
    const user = userEvent.setup();
    const { container } = renderStudio();

    await user.type(await screen.findByPlaceholderText('https://portal.alepay.vn/login'), 'https://x.com');
    await user.click(screen.getByText(START_BTN));
    await waitFor(() => expect(FakeWS.last).not.toBeNull());
    const ws = FakeWS.last!;
    ws.onopen?.();
    ws.onmessage?.({ data: JSON.stringify({ type: 'select_open', rect: { x: 0, y: 0, width: 50, height: 20 }, options: [{ value: 'a', label: 'A', selected: false }] }) });
    await screen.findByTestId('select-overlay');

    const canvas = container.querySelector('canvas')!;
    const before = ws.sent.length;
    fireEvent.mouseDown(canvas, { clientX: 5, clientY: 5 });
    // The overlay is dismissed and NO click was forwarded.
    await waitFor(() => expect(screen.queryByTestId('select-overlay')).not.toBeInTheDocument());
    expect(ws.sent.length).toBe(before);
  });

  it('Escape stops the recording (keyboard handler → handleStop)', async () => {
    (api.recordingStart as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'rec-9', session_id: 'sid', ws_url: 'ws://host/stream',
    });
    const user = userEvent.setup();
    renderStudio();

    await user.type(await screen.findByPlaceholderText('https://portal.alepay.vn/login'), 'https://x.com');
    await user.click(screen.getByText(START_BTN));
    await waitFor(() => expect(FakeWS.last).not.toBeNull());
    FakeWS.last!.onopen?.();
    await waitFor(() => expect(screen.getByText('Recording...')).toBeInTheDocument());

    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(api.recordingStop).toHaveBeenCalledWith('a1', 'rec-9'));
  });

  it('the re-record button on the lost banner reopens a recording session', async () => {
    (api.recordingStart as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'rec-9', session_id: 'sid', ws_url: 'ws://host/stream',
    });
    const user = userEvent.setup();
    renderStudio();

    await user.type(await screen.findByPlaceholderText('https://portal.alepay.vn/login'), 'https://x.com');
    await user.click(screen.getByText(START_BTN));
    await waitFor(() => expect(FakeWS.last).not.toBeNull());
    FakeWS.last!.onopen?.();
    FakeWS.last!.onclose?.({ code: 4010 });
    await screen.findByTestId('recording-lost-banner');

    // The banner's "Re-record" button calls startRecording again → a 2nd recordingStart.
    const banner = screen.getByTestId('recording-lost-banner');
    await user.click(within(banner).getByText('Re-record'));
    await waitFor(() => expect(api.recordingStart).toHaveBeenCalledTimes(2));
  });

  it('lists captured sessions in the reuse picker and rides the chosen one into recordingStart', async () => {
    (api.listSessions as ReturnType<typeof vi.fn>).mockResolvedValue([
      { key: 'sess-cap', name: 'ALEPAY login', status: 'captured' },
      { key: 'sess-old', name: 'stale', status: 'expired' }, // filtered out (not captured)
    ]);
    (api.recordingStart as ReturnType<typeof vi.fn>).mockResolvedValue({
      recording_id: 'rec-9', session_id: 'sid', ws_url: 'ws://host/stream',
    });
    const user = userEvent.setup();
    renderStudio();

    // Only the captured session is offered.
    const picker = await screen.findByTestId('reuse-session-select');
    expect(within(picker).getByText('ALEPAY login')).toBeInTheDocument();
    expect(within(picker).queryByText('stale')).not.toBeInTheDocument();

    await user.type(screen.getByPlaceholderText('https://portal.alepay.vn/login'), 'https://x.com');
    await user.selectOptions(picker, 'sess-cap');
    await user.click(screen.getByText(START_BTN));

    await waitFor(() => expect(api.recordingStart).toHaveBeenCalledTimes(1));
    expect((api.recordingStart as ReturnType<typeof vi.fn>).mock.calls[0][1]).toMatchObject({ session_ref: 'sess-cap' });
  });

  // D5 (bug 2.2 layer 2): BE flags captured sessions with no known expiry via
  // `expiry_unknown`. The reuse picker must append a re-login warning to those
  // options so the user doesn't ride a possibly-dead session into a recording.
  it('appends the unknown-expiry re-login warning to a picker option flagged by the BE (D5)', async () => {
    (api.listSessions as ReturnType<typeof vi.fn>).mockResolvedValue([
      { key: 'sess-known', name: 'Fresh login', status: 'captured', expiry_unknown: false },
      { key: 'sess-unknown', name: 'Stale-maybe', status: 'captured', expiry_unknown: true },
    ]);
    renderStudio();

    const picker = await screen.findByTestId('reuse-session-select');
    // The flagged session carries the warning suffix (from i18n sessions.expiryUnknownSuffix) …
    expect(within(picker).getByText('Stale-maybe — unknown expiry, re-login recommended')).toBeInTheDocument();
    // … while a session with a known expiry stays clean.
    expect(within(picker).getByText('Fresh login')).toBeInTheDocument();
  });
});
