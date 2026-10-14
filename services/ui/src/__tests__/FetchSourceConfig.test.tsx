import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';

// ─── Mocks ───────────────────────────────────────────────────────────────────
// react-router-dom: RecordingSourceConfig (teach CTA) + BindSessionDialog use useNavigate.
vi.mock('react-router-dom', () => ({ useNavigate: () => vi.fn() }));

vi.mock('@/lib/api', () => ({
  api: {
    setFetchSource: vi.fn(() => Promise.resolve({ spec: { operations: [] }, version: 2 })),
    listLiveCapabilities: vi.fn(() => Promise.resolve({ capabilities: [] })),
    intakeSampleColumns: vi.fn(() => Promise.resolve({ columns: [] })),
    // UploadSourceConfig (mounted by the shared dispatcher for a source=upload fetch op)
    // restores its slot via GET /intake on mount and deletes via DELETE — mock both so the
    // mount effect doesn't throw `api.getIntake is not a function` (pre-existing red).
    getIntake: vi.fn(() => Promise.resolve({ sample_columns: {} })),
    deleteSampleFile: vi.fn(() => Promise.resolve({ ok: true, slot: null })),
    upload: vi.fn(() => Promise.resolve({ upload_id: 'up1', filename: 'sample.pdf', path: '/tmp/sample.pdf', key: 'uploads/sample.pdf' })),
    getAgentSpec: vi.fn(),
    updateAgentSpec: vi.fn(),
    teamPropose: vi.fn(),
    teamSpecEdit: vi.fn(),
    teamSpecEditApprove: vi.fn(),
    listSessions: vi.fn(() => Promise.resolve([])),
    bindSessionAgent: vi.fn(),
    // ToolPicker / AgentSpecRows (mounted inside AgentSpecForm advanced) read these.
    listTools: vi.fn(() => Promise.resolve([])),
    getArchetypes: vi.fn(() => Promise.resolve([])),
    getBuilderKinds: vi.fn(() => Promise.resolve({
      op_kinds: ['merge', 'transform', 'fetch', 'aggregate'],
      ac_kinds: ['output_schema'],
      step_types: ['fetch', 'transform'],
    })),
  },
}));

import { api } from '@/lib/api';
import { FetchSourceConfig } from '@/pages-next/teamCreation/FetchSourceConfig';
import { LiveSourceConfig } from '@/pages-next/teamCreation/LiveSourceConfig';
import { AgentOperationsList } from '@/pages-next/teamCreation/AgentOperationsList';
import { AgentSpecForm } from '@/components/builder/AgentSpecForm';
import { AgentProfilePanel } from '@/components/builder/AgentProfilePanel';
import type { AgentSpec, SpecOperation } from '@/types/agent-spec';
import type { LiveCapability } from '@/lib/api';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

const fetchOp = (source: string, extra: Record<string, unknown> = {}): SpecOperation =>
  ({ id: 'op_fetch', kind: 'fetch', params: { source, ...extra } });

function specWith(ops: SpecOperation[]): AgentSpec {
  return {
    agent_id: 'a', name: 'An Khoa', archetype: 'fetch', mission: 'Fetch data',
    inputs: [], outputs: [], operations: ops, acceptance_criteria: [], version: 1,
  };
}

const PRICE_CAP: LiveCapability = {
  id: 'fetch_competitor_prices', access_method: 'fetch_competitor_prices',
  label: 'Competitor prices (public)', description: 'Crawl competitor public prices',
  needs_session: false, session_role: null,
  params: [{
    name: 'targets', type: 'array', label: 'SKUs to track', required: false, placeholder: '',
    item_fields: [
      { name: 'sku', type: 'string', label: 'Our SKU', required: true, placeholder: 'SP1' },
      { name: 'url', type: 'string', label: 'Competitor URL', required: true, placeholder: 'https://' },
    ],
  }],
};
const TAX_CAP: LiveCapability = {
  id: 'fetch_cqt_sources', access_method: 'fetch_cqt_sources',
  label: 'CQT portal', description: 'Tax portal export', needs_session: true, session_role: 'fetch.cqt',
  params: [{ name: 'tax_code', type: 'string', label: 'Tax code', required: true, placeholder: '0100109106' }],
};

// ── 1. Dispatcher renders the correct panel per source ───────────────────────
describe('FetchSourceConfig — single shared dispatcher', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('uploads a document through /uploads instead of tabular sample-columns', async () => {
    const user = userEvent.setup();
    render(<FetchSourceConfig sessionId="s" agentId="a" op={fetchOp('upload', { content_kind: 'document', name: 'document' })} />, { wrapper });
    const input = screen.getByTestId('sample-uploader-input-document') as HTMLInputElement;
    expect(input.accept).toContain('.pdf');
    await user.upload(input, new File(['%PDF-1.7'], 'sample.pdf', { type: 'application/pdf' }));
    await waitFor(() => expect(api.upload).toHaveBeenCalledTimes(1));
    expect(api.intakeSampleColumns).not.toHaveBeenCalled();
  });

  it('returns null for a non-fetch op', () => {
    render(<FetchSourceConfig sessionId="s" agentId="a" op={{ id: 'op_merge', kind: 'merge' }} />, { wrapper });
    expect(screen.queryByTestId('fetch-source-config-a-op_merge')).not.toBeInTheDocument();
  });

  it('renders the api panel when source=api', () => {
    render(<FetchSourceConfig sessionId="s" agentId="a" op={fetchOp('api')} />, { wrapper });
    expect(screen.getByTestId('fetch-source-config-a-op_fetch')).toBeInTheDocument();
    expect(screen.getByTestId('api-config-a-op_fetch')).toBeInTheDocument();
    expect(screen.queryByTestId('recording-config-a-op_fetch')).not.toBeInTheDocument();
  });

  it('renders the recording panel (teach CTA + status) when source=recording', () => {
    render(<FetchSourceConfig sessionId="s" agentId="a" op={fetchOp('recording')} />, { wrapper });
    expect(screen.getByTestId('recording-config-a-op_fetch')).toBeInTheDocument();
    expect(screen.getByTestId('recording-teach-btn-a')).toBeInTheDocument();
    expect(screen.getByTestId('recording-status-a')).toBeInTheDocument();
    expect(screen.queryByTestId('api-config-a-op_fetch')).not.toBeInTheDocument();
  });

  it('recording status reflects taught vs pending recording_id', () => {
    const { rerender } = render(
      <FetchSourceConfig sessionId="s" agentId="a" op={fetchOp('recording', { recording_id: 'rec_pending_x' })} />, { wrapper });
    expect(screen.getByTestId('recording-status-a')).toHaveTextContent('Needs teaching');
    rerender(<FetchSourceConfig sessionId="s" agentId="a" op={fetchOp('recording', { recording_id: 'rec_123' })} />);
    expect(screen.getByTestId('recording-status-a')).toHaveTextContent('Taught');
  });

  it('renders the upload panel when source=upload', () => {
    render(<FetchSourceConfig sessionId="s" agentId="a" op={fetchOp('upload')} />, { wrapper });
    expect(screen.getByTestId('upload-config-a-op_fetch')).toBeInTheDocument();
    expect(screen.getByTestId('upload-name-a')).toBeInTheDocument();
  });

  it('renders the live panel when source=live', async () => {
    render(<FetchSourceConfig sessionId="s" agentId="a" op={fetchOp('live')} />, { wrapper });
    expect(screen.getByTestId('live-config-a-op_fetch')).toBeInTheDocument();
    // Await the async capability load to settle (avoids act warnings).
    await waitFor(() => expect(screen.getByTestId('live-capability-select-a')).toBeInTheDocument());
  });
});

// ── 2. LiveSourceConfig: capabilities + dynamic params + needs_session ───────
describe('LiveSourceConfig — capability picker', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('loads capabilities and renders the picker + choose-first hint when none selected', async () => {
    (api.listLiveCapabilities as ReturnType<typeof vi.fn>).mockResolvedValue({ capabilities: [PRICE_CAP, TAX_CAP] });
    render(<LiveSourceConfig sessionId="s" agentId="a" op={fetchOp('live')} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('live-capability-select-a')).toBeInTheDocument());
    expect(api.listLiveCapabilities).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId('live-choose-first-a')).toBeInTheDocument();
  });

  it('renders a DYNAMIC array param form (repeatable item fields) for the selected capability', async () => {
    (api.listLiveCapabilities as ReturnType<typeof vi.fn>).mockResolvedValue({ capabilities: [PRICE_CAP] });
    const user = userEvent.setup();
    render(
      <LiveSourceConfig sessionId="s" agentId="a" op={fetchOp('live', { access_method: 'fetch_competitor_prices' })} />,
      { wrapper });
    // The targets array param renders once caps load + the op's access_method resolves.
    await waitFor(() => expect(screen.getByTestId('live-param-array-a-targets')).toBeInTheDocument());
    expect(screen.queryByTestId('live-needs-session-a')).not.toBeInTheDocument();
    // Adding an item reveals the declared item_fields (sku + url).
    await user.click(screen.getByTestId('live-param-array-a-targets-add'));
    expect(screen.getByTestId('live-param-array-a-targets-0-sku')).toBeInTheDocument();
    expect(screen.getByTestId('live-param-array-a-targets-0-url')).toBeInTheDocument();
  });

  it('shows the needs_session note + bind CTA and a scalar param for a needs_session capability', async () => {
    (api.listLiveCapabilities as ReturnType<typeof vi.fn>).mockResolvedValue({ capabilities: [TAX_CAP] });
    render(
      <LiveSourceConfig sessionId="s" agentId="a" op={fetchOp('live', { access_method: 'fetch_cqt_sources' })} />,
      { wrapper });
    await waitFor(() => expect(screen.getByTestId('live-needs-session-a')).toBeInTheDocument());
    expect(screen.getByTestId('live-bind-session-a')).toBeInTheDocument();
    expect(screen.getByTestId('live-param-a-tax_code')).toBeInTheDocument();
  });

  it('saves via setFetchSource(source="live", {access_method, params})', async () => {
    (api.listLiveCapabilities as ReturnType<typeof vi.fn>).mockResolvedValue({ capabilities: [TAX_CAP] });
    (api.setFetchSource as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: { operations: [] }, version: 3 });
    const user = userEvent.setup();
    render(
      <LiveSourceConfig sessionId="s" agentId="a" op={fetchOp('live', { access_method: 'fetch_cqt_sources' })} />,
      { wrapper });
    await waitFor(() => expect(screen.getByTestId('live-param-a-tax_code')).toBeInTheDocument());
    await user.type(screen.getByTestId('live-param-a-tax_code'), '0100109106');
    await user.click(screen.getByTestId('live-config-save-a'));
    await waitFor(() => expect(api.setFetchSource).toHaveBeenCalledTimes(1));
    const [sid, aid, opId, source, config] = (api.setFetchSource as ReturnType<typeof vi.fn>).mock.calls[0];
    expect([sid, aid, opId, source]).toEqual(['s', 'a', 'op_fetch', 'live']);
    expect(config).toEqual({ access_method: 'fetch_cqt_sources', params: { tax_code: '0100109106' } });
  });

  it('surfaces the load error inline when listLiveCapabilities fails', async () => {
    (api.listLiveCapabilities as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('boom'));
    render(<LiveSourceConfig sessionId="s" agentId="a" op={fetchOp('live')} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('live-load-error-a')).toBeInTheDocument());
  });
});

// ── 3. All 3 surfaces mount the SAME shared dispatcher ───────────────────────
describe('all 3 agent surfaces mount FetchSourceConfig (one shared surface)', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('Đề xuất (AgentOperationsList) mounts the dispatcher for a fetch op', () => {
    render(<AgentOperationsList agentId="a" sessionId="s" spec={specWith([fetchOp('upload')])} />, { wrapper });
    expect(screen.getByTestId('fetch-source-config-a-op_fetch')).toBeInTheDocument();
    expect(screen.getByTestId('upload-config-a-op_fetch')).toBeInTheDocument();
  });

  it('Đặc tả (AgentSpecForm) mounts the dispatcher for a fetch op', async () => {
    render(<AgentSpecForm sessionId="s" agentId="a" initialSpec={specWith([fetchOp('upload')])} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    expect(screen.getByTestId('fetch-source-config-a-op_fetch')).toBeInTheDocument();
  });

  it('AgentProfilePanel mounts the dispatcher for a fetch op', async () => {
    (api.getAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue(specWith([fetchOp('upload')]));
    const agent = { id: 'a', name: 'An Khoa', archetype: 'fetch', mission: 'Fetch data', config_draft: {} };
    render(<AgentProfilePanel agent={agent} open onClose={() => {}} sessionId="s" />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-fetch-source-section')).toBeInTheDocument());
    expect(screen.getByTestId('fetch-source-config-a-op_fetch')).toBeInTheDocument();
  });
});
