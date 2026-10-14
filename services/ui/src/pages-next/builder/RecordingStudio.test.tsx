import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, act, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClientProvider, QueryClient } from '@tanstack/react-query';
import { IntlProvider } from 'react-intl';
import RecordingStudio from './RecordingStudio';

// Mock api
const mockRecordingStart = vi.fn();
const mockRecordingStop = vi.fn();
const mockPortalCatalog = vi.fn();
vi.mock('@/lib/api', () => ({
  api: {
    recordingStart: (...args: unknown[]) => mockRecordingStart(...args),
    recordingStop: (...args: unknown[]) => mockRecordingStop(...args),
    recordingDiscard: vi.fn().mockResolvedValue({}),
    listSessions: vi.fn().mockResolvedValue([]),
    portalCatalog: (...args: unknown[]) => mockPortalCatalog(...args),
  },
}));

// Mock navigate
const mockNavigate = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom');
  return { ...actual, useNavigate: () => mockNavigate };
});

// Mock WebSocket
class MockWebSocket {
  static instances: MockWebSocket[] = [];
  binaryType = 'arraybuffer';
  readyState = WebSocket.OPEN;
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: unknown }) => void) | null = null;
  onclose: ((e: { code: number; reason?: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  close = vi.fn();
  send = vi.fn();
  constructor() { MockWebSocket.instances.push(this); }
}

function Wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="vi" messages={{}}>
        <MemoryRouter initialEntries={['/builder/agents/agent-1/recording-studio']}>
          <Routes>
            <Route path="/builder/agents/:agentId/recording-studio" element={children} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

/** Helper: render component, type URL and click start to trigger WS creation. */
async function startRecordingSession(user: ReturnType<typeof userEvent.setup>) {
  render(<RecordingStudio />, { wrapper: Wrapper });
  // Type a target URL (input type=url is not a textbox role, use placeholder)
  const urlInput = screen.getByPlaceholderText(/portal\.alepay/i);
  await user.type(urlInput, 'https://example.com');
  // Click "Bắt đầu ghi" (defaultMessage rendered since locale messages = {})
  const startBtn = screen.getByText('Bắt đầu ghi');
  await user.click(startBtn);
  // Wait for WS to be created (happens inside startRecording after api.recordingStart resolves)
  await vi.waitFor(() => expect(MockWebSocket.instances.length).toBe(1));
  return MockWebSocket.instances[0];
}

describe('RecordingStudio', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    MockWebSocket.instances = [];
    vi.stubGlobal('WebSocket', MockWebSocket);
    mockRecordingStart.mockResolvedValue({ recording_id: 'rec-1', session_id: 's-1', ws_url: '/ws/rec' });
    mockRecordingStop.mockResolvedValue({ recording_id: 'rec-1', version: 1, step_count: 3, status: 'draft' });
    mockPortalCatalog.mockResolvedValue([]);
  });

  it('connects and renders step events', async () => {
    const user = userEvent.setup();
    const ws = await startRecordingSession(user);

    // Simulate open
    act(() => { ws.onopen?.(); });

    // Simulate 3 step events
    const steps = [
      { seq: 0, action: 'navigate', description_auto: 'Chuyển hướng', sensitive: false, selectors: [] },
      { seq: 1, action: 'click', description_auto: 'Click nút', sensitive: false, selectors: [] },
      { seq: 2, action: 'input', description_auto: 'Nhập mật khẩu', sensitive: true, selectors: [] },
    ];
    for (const step of steps) {
      act(() => { ws.onmessage?.({ data: JSON.stringify({ type: 'step', step }) }); });
    }

    expect(screen.getByText('Chuyển hướng')).toBeDefined();
    expect(screen.getByText('Click nút')).toBeDefined();
    expect(screen.getByText('Nhập mật khẩu')).toBeDefined();
  });

  it('stop button calls api.recordingStop and navigates to review', async () => {
    const user = userEvent.setup();
    const ws = await startRecordingSession(user);
    act(() => { ws.onopen?.(); });

    const stopBtn = screen.getByText('Dừng ghi');
    await user.click(stopBtn);

    expect(mockRecordingStop).toHaveBeenCalledWith('agent-1', 'rec-1');
    expect(mockNavigate).toHaveBeenCalledWith('/builder/agents/agent-1/recordings/rec-1/review');
  });

  // R-2 graceful state-loss (spec §D-2): an api restart wipes the in-process
  // recording → BE closes the live /stream WS with code 4010. The studio must
  // surface a clear "re-record" banner instead of a silent blank screen.
  it('shows the lost-on-restart banner with a re-record action on WS close code 4010', async () => {
    const user = userEvent.setup();
    const ws = await startRecordingSession(user);
    act(() => { ws.onopen?.(); });

    // No banner while the session is live.
    expect(screen.queryByTestId('recording-lost-banner')).toBeNull();

    // Simulate the BE closing the live WS because state was lost on restart.
    act(() => { ws.onclose?.({ code: 4010, reason: 'session lost on restart — re-record' }); });

    const banner = screen.getByTestId('recording-lost-banner');
    expect(banner).toBeDefined();
    // Title + body + retry action render (defaultMessage, since locale messages = {}).
    expect(screen.getByText('Phiên ghi hình đã mất')).toBeDefined();
    expect(
      screen.getByText('Hệ thống vừa khởi động lại nên phiên ghi hình trước không còn — vui lòng bấm Ghi lại.'),
    ).toBeDefined();
    expect(screen.getByText('Ghi lại')).toBeDefined();

    // Re-record reuses the start handler → a fresh recordingStart call + new WS.
    await user.click(screen.getByText('Ghi lại'));
    await vi.waitFor(() => expect(mockRecordingStart).toHaveBeenCalledTimes(2));
    await vi.waitFor(() => expect(MockWebSocket.instances.length).toBe(2));
    // Banner clears once a new session is starting.
    expect(screen.queryByTestId('recording-lost-banner')).toBeNull();
  });

  it('does NOT show the lost-on-restart banner on a normal WS close', async () => {
    const user = userEvent.setup();
    const ws = await startRecordingSession(user);
    act(() => { ws.onopen?.(); });

    // Normal close (e.g. user-initiated stop / 1000) must keep existing behavior.
    act(() => { ws.onclose?.({ code: 1000, reason: '' }); });

    expect(screen.queryByTestId('recording-lost-banner')).toBeNull();
    expect(screen.queryByText('Phiên ghi hình đã mất')).toBeNull();
  });

  // A slow start (request + browser launch on the pool) must be single-flight:
  // a same-tick double-Enter during the in-flight window must NOT spawn a second
  // recordingStart (which the BE rejects with RECORDING_BUSY), and the loading
  // overlay must show while the browser opens.
  it('double-fire fires recordingStart once and shows the loading overlay while connecting', async () => {
    const user = userEvent.setup();
    // Hold recordingStart pending so both Enters land inside the in-flight window.
    let resolveStart: (v: { recording_id: string; session_id: string; ws_url: string }) => void = () => {};
    mockRecordingStart.mockImplementation(
      () => new Promise((resolve) => { resolveStart = resolve; }),
    );

    render(<RecordingStudio />, { wrapper: Wrapper });
    const urlInput = screen.getByPlaceholderText(/portal\.alepay/i);
    await user.type(urlInput, 'https://example.com');

    // Fire TWO Enter key-downs in the SAME tick (before React flushes the
    // 'connecting' re-render that unmounts the input). This is the real
    // same-tick double-fire the synchronous startingRef guard exists to block —
    // without the guard both key-downs call startRecording → two recordingStart
    // requests → RECORDING_BUSY. fireEvent dispatches synchronously, unlike
    // userEvent which awaits a re-render between actions.
    const enter = { key: 'Enter', code: 'Enter', charCode: 13, keyCode: 13 };
    act(() => {
      fireEvent.keyDown(urlInput, enter);
      fireEvent.keyDown(urlInput, enter);
    });

    // The loading overlay is visible while the recording browser opens.
    expect(screen.getByTestId('recording-connecting')).toBeDefined();
    // Exactly one start request despite the double Enter (single-flight guard).
    expect(mockRecordingStart).toHaveBeenCalledTimes(1);

    // Resolving the start opens the WS; once it connects the overlay clears.
    await act(async () => {
      resolveStart({ recording_id: 'rec-1', session_id: 's-1', ws_url: '/ws/rec' });
    });
    await vi.waitFor(() => expect(MockWebSocket.instances.length).toBe(1));
    act(() => { MockWebSocket.instances[0].onopen?.(); });
    expect(screen.queryByTestId('recording-connecting')).toBeNull();
  });

  // Recognized portal (spec recording-authenticated-replay): a typed URL matching a
  // catalogued portal passes that portal's login success_pattern to recordingStart so
  // the BE auto-captures the login session — and shows a "recognized" hint.
  it('passes the catalogued success_pattern for a recognized portal URL', async () => {
    mockPortalCatalog.mockResolvedValue([
      { display_name: 'Report FRT', login_url: 'https://report.frt.vn', success_pattern: 'signin-oidc|/home|dashboard' },
    ]);
    const user = userEvent.setup();
    render(<RecordingStudio />, { wrapper: Wrapper });
    const urlInput = screen.getByPlaceholderText(/portal\.alepay/i);
    await user.type(urlInput, 'https://report.frt.vn/');
    // Hint appears once the catalog loads and the URL matches by host.
    await vi.waitFor(() => expect(screen.getByTestId('recognized-portal')).toBeDefined());
    await user.click(screen.getByText('Bắt đầu ghi'));
    await vi.waitFor(() => expect(mockRecordingStart).toHaveBeenCalledTimes(1));
    expect(mockRecordingStart).toHaveBeenCalledWith('agent-1', {
      target_url: 'https://report.frt.vn/',
      success_pattern: 'signin-oidc|/home|dashboard',
      session_ref: null,
      team_session_id: null,
    });
  });

  it('passes success_pattern null for an unrecognized portal URL', async () => {
    const user = userEvent.setup();
    render(<RecordingStudio />, { wrapper: Wrapper });
    const urlInput = screen.getByPlaceholderText(/portal\.alepay/i);
    await user.type(urlInput, 'https://example.com');
    await user.click(screen.getByText('Bắt đầu ghi'));
    await vi.waitFor(() => expect(mockRecordingStart).toHaveBeenCalledTimes(1));
    expect(mockRecordingStart).toHaveBeenCalledWith('agent-1', {
      target_url: 'https://example.com',
      success_pattern: null,
      session_ref: null,
      team_session_id: null,
    });
    expect(screen.queryByTestId('recognized-portal')).toBeNull();
  });

  // D4: team_session_id is passed from ?session= search param
  it('passes team_session_id from search params to recordingStart body', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const WrapperWithSession = ({ children }: { children: React.ReactNode }) => (
      <QueryClientProvider client={qc}>
        <IntlProvider locale="vi" messages={{}}>
          <MemoryRouter initialEntries={['/builder/agents/agent-1/recording-studio?from=teams&session=ts_abc123']}>
            <Routes>
              <Route path="/builder/agents/:agentId/recording-studio" element={children} />
            </Routes>
          </MemoryRouter>
        </IntlProvider>
      </QueryClientProvider>
    );
    const user = userEvent.setup();
    render(<RecordingStudio />, { wrapper: WrapperWithSession });
    const urlInput = screen.getByPlaceholderText(/portal\.alepay/i);
    await user.type(urlInput, 'https://portal.test');
    await user.click(screen.getByText('Bắt đầu ghi'));
    await vi.waitFor(() => expect(mockRecordingStart).toHaveBeenCalledTimes(1));
    expect(mockRecordingStart).toHaveBeenCalledWith('agent-1', {
      target_url: 'https://portal.test',
      success_pattern: null,
      session_ref: null,
      team_session_id: 'ts_abc123',
    });
  });
});
