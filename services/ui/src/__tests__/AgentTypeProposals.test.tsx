import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    listAgentTypeProposals: vi.fn(),
    approveAgentTypeProposal: vi.fn(),
    rejectAgentTypeProposal: vi.fn(),
    proposeAgentType: vi.fn(),
    getAgentTypeProposal: vi.fn(),
    editAgentTypeProposal: vi.fn(),
    withdrawAgentTypeProposal: vi.fn(),
    getArchetypes: vi.fn(),
    listTools: vi.fn(),
    listCapabilities: vi.fn(),
    user: vi.fn(),
  },
}));

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { api } from '@/lib/api';
import { ApiError } from '@/lib/api-errors';
import AgentTypeProposals from '@/pages-next/AgentTypeProposals';
import type { Archetype, AgentTypeProposal, Capability, ToolDescriptor } from '@/types/api';

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const result = render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <AgentTypeProposals />
      </IntlProvider>
    </QueryClientProvider>,
  );
  return { ...result, qc };
}

const PENDING: AgentTypeProposal = {
  id: 'p1',
  proposed_id: 'custom_fetch',
  reason: 'Need a custom fetcher',
  suggested_config_schema: { type: 'object', properties: {} },
  proposed_by: 'an_user',
  tenant_id: 'fptshop',
  status: 'pending',
  created_at: new Date().toISOString(),
  history: [{ action: 'proposed', by: 'an_user', at: new Date().toISOString() }],
};

const ARCHETYPES: Archetype[] = [
  { type_id: 'fetch', display_name: 'Fetcher', description: '', config_schema: {}, delegation_level: 1, default_tools: ['http_fetch'] },
  { type_id: 'reconcile', display_name: 'Reconciler', description: '', config_schema: {}, delegation_level: 3 },
];

const TOOLS: ToolDescriptor[] = [
  { name: 'http_fetch', description: 'Fetch a URL', version: '1.0.0', input_schema: {}, output_schema: {}, risk_level: 'low', delegation_level: 'L1' },
  { name: 'execute_action', description: 'Run a risky action', version: '1.0.0', input_schema: {}, output_schema: {}, risk_level: 'high', delegation_level: 'L4' },
];

const CAPABILITIES: Capability[] = [
  { name: 'data.fetch', description: 'Fetch data', risk_level: 'normal' },
  { name: 'tax.submit', description: 'Submit to tax portal', risk_level: 'high' },
];

const fn = (m: unknown) => m as ReturnType<typeof vi.fn>;

async function openProposeTab() {
  const rendered = renderPage();
  const user = userEvent.setup();
  await user.click(await screen.findByRole('tab', { name: enMessages['atp.tab.propose'] }));
  await waitFor(() => expect(screen.getByTestId('atp-propose-panel')).toBeInTheDocument());
  return { user, ...rendered };
}

describe('AgentTypeProposals', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // Reference-panel fetches default to the happy path; list-only tests don't
    // open the propose tab so these are harmless defaults.
    fn(api.getArchetypes).mockResolvedValue(ARCHETYPES);
    fn(api.listTools).mockResolvedValue(TOOLS);
    fn(api.listCapabilities).mockResolvedValue(CAPABILITIES);
    // Current user defaults to the proposer of the PENDING fixture so owner-only
    // affordances (Edit/Withdraw) show. Tests override to a non-owner as needed.
    fn(api.user).mockReturnValue({ username: 'an_user', email: 'an_user@local', roles: [] });
  });

  it('lists pending proposals with approve/reject actions', async () => {
    (api.listAgentTypeProposals as ReturnType<typeof vi.fn>).mockResolvedValue([PENDING]);
    renderPage();

    await waitFor(() => expect(screen.getByTestId('proposal-card')).toBeInTheDocument());
    expect(screen.getByText('custom_fetch')).toBeInTheDocument();
    expect(screen.getByTestId('atp-approve')).toBeInTheDocument();
    expect(screen.getByTestId('atp-reject-open')).toBeInTheDocument();
  });

  it('approves a proposal', async () => {
    (api.listAgentTypeProposals as ReturnType<typeof vi.fn>).mockResolvedValue([PENDING]);
    (api.approveAgentTypeProposal as ReturnType<typeof vi.fn>).mockResolvedValue({ ...PENDING, status: 'approved' });
    const user = userEvent.setup();
    renderPage();

    await waitFor(() => expect(screen.getByTestId('atp-approve')).toBeInTheDocument());
    await user.click(screen.getByTestId('atp-approve'));
    await waitFor(() => expect(api.approveAgentTypeProposal).toHaveBeenCalledWith('p1'));
  });

  it('requires a reason to reject (confirm disabled until typed)', async () => {
    (api.listAgentTypeProposals as ReturnType<typeof vi.fn>).mockResolvedValue([PENDING]);
    (api.rejectAgentTypeProposal as ReturnType<typeof vi.fn>).mockResolvedValue({ ...PENDING, status: 'rejected' });
    const user = userEvent.setup();
    renderPage();

    await waitFor(() => expect(screen.getByTestId('atp-reject-open')).toBeInTheDocument());
    await user.click(screen.getByTestId('atp-reject-open'));

    const confirm = await screen.findByTestId('atp-reject-confirm');
    expect(confirm).toBeDisabled();

    await user.type(screen.getByTestId('atp-reject-reason'), 'Not useful');
    expect(confirm).not.toBeDisabled();
    await user.click(confirm);
    await waitFor(() => expect(api.rejectAgentTypeProposal).toHaveBeenCalledWith('p1', 'Not useful'));
  });

  // ── Propose tab: reference panel ────────────────────────────────────────────

  it('reference panel renders one row per archetype, tool and capability', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    await openProposeTab();

    // Archetypes — display_name + type_id (mono).
    await waitFor(() => expect(screen.getByTestId('atp-ref-archetype-fetch')).toBeInTheDocument());
    expect(screen.getByTestId('atp-ref-archetype-reconcile')).toBeInTheDocument();
    expect(screen.getByText('Fetcher')).toBeInTheDocument();
    expect(screen.getByText('Reconciler')).toBeInTheDocument();

    // Tools — name + risk/delegation badges (read-only ToolList row). `http_fetch`
    // also appears as a default_tools chip on the fetch archetype, so scope the
    // name/risk assertions to the tool-ref row to disambiguate.
    const httpRow = await screen.findByTestId('tool-ref-row-http_fetch');
    expect(httpRow).toBeInTheDocument();
    expect(httpRow).toHaveTextContent('http_fetch');
    const execRow = screen.getByTestId('tool-ref-row-execute_action');
    expect(execRow).toBeInTheDocument();
    // Risk badge text rendered for the (high-risk) tool row.
    expect(execRow).toHaveTextContent('Risk: high');

    // Capabilities — one row each.
    await waitFor(() => expect(screen.getByTestId('atp-ref-capability-data.fetch')).toBeInTheDocument());
    expect(screen.getByTestId('atp-ref-capability-tax.submit')).toBeInTheDocument();
  });

  it('reference panel FAIL-SOFT: tools reject → archetypes still render', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    fn(api.listTools).mockRejectedValue(new Error('403 Forbidden'));
    await openProposeTab();

    // Archetypes still show despite the tools fetch failing.
    await waitFor(() => expect(screen.getByTestId('atp-ref-archetype-fetch')).toBeInTheDocument());
    // Tools section degrades to the empty hint, not an error/crash.
    await waitFor(() => expect(screen.getByText(enMessages['atp.reference.tools.empty'])).toBeInTheDocument());
  });

  // ── Propose tab: form ───────────────────────────────────────────────────────

  it('blocks submit on an empty proposed_id', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    const { user } = await openProposeTab();

    const submit = screen.getByTestId('atp-propose-submit');
    // Empty id → submit disabled.
    expect(submit).toBeDisabled();

    // Type then clear → still blocked, and clicking never calls the API.
    await user.type(screen.getByTestId('atp-proposed-id'), '  ');
    expect(submit).toBeDisabled();
    expect(api.proposeAgentType).not.toHaveBeenCalled();
  });

  it('rejects malformed JSON in the config schema client-side', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    const { user } = await openProposeTab();

    await user.type(screen.getByTestId('atp-proposed-id'), 'custom_fetch');
    const schema = screen.getByTestId('atp-schema');
    await user.clear(schema);
    // `{{` types a literal `{` (userEvent treats a lone `{` as a key delimiter).
    await user.type(schema, '{{ not valid json ');
    await user.click(screen.getByTestId('atp-propose-submit'));

    await waitFor(() => expect(screen.getByTestId('atp-propose-error'))
      .toHaveTextContent(enMessages['atp.propose.error.invalidJson']));
    expect(api.proposeAgentType).not.toHaveBeenCalled();
  });

  it('submits the parsed body and invalidates [agent-type-proposals]', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    fn(api.proposeAgentType).mockResolvedValue({ ...PENDING, id: 'p2' });
    const { qc } = renderPage();
    const invalidateSpy = vi.spyOn(qc, 'invalidateQueries');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('tab', { name: enMessages['atp.tab.propose'] }));
    await waitFor(() => expect(screen.getByTestId('atp-propose-panel')).toBeInTheDocument());

    await user.type(screen.getByTestId('atp-proposed-id'), 'custom_fetch');
    await user.type(screen.getByTestId('atp-reason'), 'Need it');
    // Set the JSON directly (avoids userEvent brace-key escaping for `{`/`}`).
    fireEvent.change(screen.getByTestId('atp-schema'), { target: { value: '{"type":"object"}' } });
    await user.click(screen.getByTestId('atp-propose-submit'));

    await waitFor(() => expect(api.proposeAgentType).toHaveBeenCalledWith({
      proposed_id: 'custom_fetch',
      reason: 'Need it',
      suggested_config_schema: { type: 'object' },
    }));
    await waitFor(() => expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['agent-type-proposals'] }));
  });

  it('surfaces a 409 PROPOSAL_INVALID inline', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    fn(api.proposeAgentType).mockRejectedValue(
      new ApiError(409, 'Conflict', JSON.stringify({ detail: { error: 'PROPOSAL_INVALID', message: 'exists' } })),
    );
    const { user } = await openProposeTab();

    await user.type(screen.getByTestId('atp-proposed-id'), 'fetch');
    await user.click(screen.getByTestId('atp-propose-submit'));

    await waitFor(() => expect(screen.getByTestId('atp-propose-error'))
      .toHaveTextContent(enMessages['atp.propose.error.duplicate']));
  });

  // ── Sub-feature 1: per-list search / filter ─────────────────────────────────

  it('filters each list by its own search box and shows the filtered-empty hint', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    const { user } = await openProposeTab();

    // Archetype search: "reconcile" keeps Reconciler, drops Fetcher.
    await waitFor(() => expect(screen.getByTestId('atp-ref-archetype-fetch')).toBeInTheDocument());
    await user.type(screen.getByTestId('atp-archetype-search'), 'reconcile');
    await waitFor(() => expect(screen.queryByTestId('atp-ref-archetype-fetch')).not.toBeInTheDocument());
    expect(screen.getByTestId('atp-ref-archetype-reconcile')).toBeInTheDocument();

    // Tool search: a term that matches nothing → distinct filtered-empty hint.
    await user.type(screen.getByTestId('atp-tool-search'), 'zzzznope');
    await waitFor(() => expect(screen.queryByTestId('tool-ref-row-http_fetch')).not.toBeInTheDocument());
    expect(screen.getAllByText(enMessages['atp.reference.empty.filtered']).length).toBeGreaterThan(0);

    // Capability search by description ("tax portal") keeps tax.submit only.
    await user.type(screen.getByTestId('atp-capability-search'), 'tax portal');
    await waitFor(() => expect(screen.queryByTestId('atp-ref-capability-data.fetch')).not.toBeInTheDocument());
    expect(screen.getByTestId('atp-ref-capability-tax.submit')).toBeInTheDocument();
  });

  // ── Sub-feature 2: drill-down detail Sheet ──────────────────────────────────

  it('opens a detail Sheet for an archetype with pretty config schema + tools + delegation', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    fn(api.getArchetypes).mockResolvedValue([
      {
        type_id: 'fetch',
        display_name: 'Fetcher',
        description: 'Fetches things',
        config_schema: { type: 'object', properties: { url: { type: 'string' } } },
        input_schema: { type: 'object' },
        output_schema: { type: 'object' },
        delegation_level: 1,
        default_tools: ['http_fetch'],
      },
      ...ARCHETYPES.filter((a) => a.type_id !== 'fetch'),
    ]);
    const { user } = await openProposeTab();

    await waitFor(() => expect(screen.getByTestId('atp-ref-archetype-fetch')).toBeInTheDocument());
    await user.click(screen.getByTestId('atp-ref-archetype-fetch'));

    const sheet = await screen.findByTestId('atp-detail-sheet');
    expect(sheet).toBeInTheDocument();
    expect(screen.getByTestId('atp-detail-title')).toHaveTextContent('Fetcher');
    // Pretty-printed config schema (substring of JSON.stringify(...,null,2)).
    expect(screen.getByTestId('atp-detail-config-schema')).toHaveTextContent('"properties"');
    expect(screen.getByTestId('atp-detail-config-schema')).toHaveTextContent('"url"');
    // Input/output schema blocks render their pretty-printed JSON too (the I/O
    // branch of ArchetypeBody — was previously an unasserted render path).
    expect(screen.getByTestId('atp-detail-input-schema')).toHaveTextContent('"type"');
    expect(screen.getByTestId('atp-detail-output-schema')).toHaveTextContent('"type"');
    // default_tools chips + delegation badge (scoped to the Sheet — the list row
    // behind it also renders an L1 badge).
    expect(screen.getByTestId('atp-detail-default-tools')).toHaveTextContent('http_fetch');
    expect(within(sheet).getByLabelText(enMessages['delegation.L1'])).toBeInTheDocument();

    // Close via Escape.
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByTestId('atp-detail-sheet')).not.toBeInTheDocument());
  });

  it('opens a detail Sheet for a tool with risk badge + I/O schema + version', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    fn(api.listTools).mockResolvedValue([
      {
        name: 'execute_action',
        description: 'Run a risky action',
        version: '2.3.1',
        input_schema: { type: 'object', properties: { cmd: { type: 'string' } } },
        output_schema: { type: 'object', properties: { ok: { type: 'boolean' } } },
        risk_level: 'high',
        delegation_level: 'L4',
      },
    ]);
    const { user } = await openProposeTab();

    const row = await screen.findByTestId('tool-ref-row-execute_action');
    await user.click(row);

    const sheet = await screen.findByTestId('atp-detail-sheet');
    expect(sheet).toHaveTextContent('Risk: high');
    expect(screen.getByTestId('atp-detail-input-schema')).toHaveTextContent('"cmd"');
    expect(screen.getByTestId('atp-detail-output-schema')).toHaveTextContent('"ok"');
    expect(sheet).toHaveTextContent('2.3.1');
  });

  it('opens a detail Sheet for a capability with name + risk badge + description', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    fn(api.listCapabilities).mockResolvedValue([
      { name: 'tax.submit', description: 'Submit to tax portal', risk_level: 'high' },
    ]);
    const { user } = await openProposeTab();

    await waitFor(() => expect(screen.getByTestId('atp-ref-capability-tax.submit')).toBeInTheDocument());
    await user.click(screen.getByTestId('atp-ref-capability-tax.submit'));

    const sheet = await screen.findByTestId('atp-detail-sheet');
    // Title = capability name; body shows risk badge + description (CapabilityBody).
    expect(screen.getByTestId('atp-detail-title')).toHaveTextContent('tax.submit');
    expect(sheet).toHaveTextContent('Risk: high');
    expect(sheet).toHaveTextContent('Submit to tax portal');
  });

  // ── Sub-feature 3: smart form (base prefill) ────────────────────────────────

  it('prefills the schema textarea from a base archetype without polluting the payload', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    fn(api.proposeAgentType).mockResolvedValue({ ...PENDING, id: 'p3' });
    const base = {
      type_id: 'fetch',
      display_name: 'Fetcher',
      description: '',
      config_schema: { type: 'object', properties: { url: { type: 'string' } } },
      delegation_level: 1,
      default_tools: ['http_fetch', 'http_post'],
    } as Archetype;
    fn(api.getArchetypes).mockResolvedValue([base, ...ARCHETYPES.filter((a) => a.type_id !== 'fetch')]);
    const { user } = await openProposeTab();

    // Select the base archetype from the picker (radix Select → option role).
    await user.click(screen.getByTestId('atp-base-select'));
    await user.click(await screen.findByRole('option', { name: 'Fetcher' }));

    // Schema textarea now equals JSON.stringify(base.config_schema, null, 2).
    const schema = screen.getByTestId('atp-schema') as HTMLTextAreaElement;
    await waitFor(() => expect(schema.value).toBe(JSON.stringify(base.config_schema, null, 2)));

    // Pristine (DEFAULT_SCHEMA/empty) overwrite is SILENT — the "replaced your
    // edits" note must be ABSENT (appliedFrom===null). Locks the negative branch
    // so a regression that always warns on every prefill cannot pass.
    expect(screen.queryByTestId('atp-base-applied')).not.toBeInTheDocument();

    // default_tools render as read-only chips; proposed_id stays empty.
    expect(screen.getByTestId('atp-base-default-tools')).toHaveTextContent('http_fetch');
    expect(screen.getByTestId('atp-base-default-tools')).toHaveTextContent('http_post');
    expect((screen.getByTestId('atp-proposed-id') as HTMLInputElement).value).toBe('');

    // Submitting still sends ONLY {proposed_id, reason, suggested_config_schema}
    // — default_tools must NOT leak into the payload.
    await user.type(screen.getByTestId('atp-proposed-id'), 'fetch_custom');
    await user.type(screen.getByTestId('atp-reason'), 'Variant');
    await user.click(screen.getByTestId('atp-propose-submit'));

    await waitFor(() => expect(api.proposeAgentType).toHaveBeenCalledWith({
      proposed_id: 'fetch_custom',
      reason: 'Variant',
      suggested_config_schema: base.config_schema,
    }));
    const body = fn(api.proposeAgentType).mock.calls[0][0] as Record<string, unknown>;
    expect(body).not.toHaveProperty('default_tools');
  });

  it('surfaces the "prefilled from" note only when it overwrites an edited schema', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    const base = {
      type_id: 'fetch',
      display_name: 'Fetcher',
      description: '',
      config_schema: { type: 'object' },
      delegation_level: 1,
    } as Archetype;
    fn(api.getArchetypes).mockResolvedValue([base, ...ARCHETYPES.filter((a) => a.type_id !== 'fetch')]);
    const { user } = await openProposeTab();

    // Edit the schema first so the prefill is destructive → note must appear.
    fireEvent.change(screen.getByTestId('atp-schema'), { target: { value: '{"custom":true}' } });
    await user.click(screen.getByTestId('atp-base-select'));
    await user.click(await screen.findByRole('option', { name: 'Fetcher' }));

    await waitFor(() => expect(screen.getByTestId('atp-base-applied')).toBeInTheDocument());
  });

  // ── Sub-feature 4: collapsible sections ─────────────────────────────────────

  it('collapses a section, hides its body, flips aria-expanded, and keeps the filter', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([]);
    const { user } = await openProposeTab();

    await waitFor(() => expect(screen.getByTestId('atp-ref-archetype-fetch')).toBeInTheDocument());

    // Apply a filter, then collapse — the filter state must survive the toggle.
    await user.type(screen.getByTestId('atp-archetype-search'), 'reconcile');
    await waitFor(() => expect(screen.queryByTestId('atp-ref-archetype-fetch')).not.toBeInTheDocument());

    const header = screen.getByTestId('atp-archetype-search-header');
    expect(header).toHaveAttribute('aria-expanded', 'true');
    await user.click(header);

    // Body (search box + rows) hidden, aria-expanded flips to false.
    expect(header).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByTestId('atp-archetype-search')).not.toBeInTheDocument();
    expect(screen.queryByTestId('atp-ref-archetype-reconcile')).not.toBeInTheDocument();

    // Re-expand → the filter ("reconcile") is preserved, so only Reconciler shows.
    await user.click(header);
    expect(header).toHaveAttribute('aria-expanded', 'true');
    expect((screen.getByTestId('atp-archetype-search') as HTMLInputElement).value).toBe('reconcile');
    expect(screen.getByTestId('atp-ref-archetype-reconcile')).toBeInTheDocument();
    expect(screen.queryByTestId('atp-ref-archetype-fetch')).not.toBeInTheDocument();
  });

  // ── Lifecycle: owner Edit/Withdraw, detail diff + history ───────────────────

  it('shows Edit + Withdraw on the owner\'s own pending row, hidden on others', async () => {
    const own = { ...PENDING, id: 'own', proposed_id: 'own_type', proposed_by: 'an_user' };
    const other = { ...PENDING, id: 'other', proposed_id: 'other_type', proposed_by: 'someone_else' };
    fn(api.listAgentTypeProposals).mockResolvedValue([own, other]);
    renderPage();

    await waitFor(() => expect(screen.getAllByTestId('proposal-card').length).toBe(2));
    // Owner row exposes Edit + Withdraw; the other row does not.
    expect(screen.getByTestId('atp-edit-open')).toBeInTheDocument();
    expect(screen.getByTestId('atp-withdraw-open')).toBeInTheDocument();
    // Exactly ONE of each — the non-owner row has neither.
    expect(screen.getAllByTestId('atp-edit-open')).toHaveLength(1);
    expect(screen.getAllByTestId('atp-withdraw-open')).toHaveLength(1);
  });

  it('edit dialog prefills reason + schema, saves via PATCH and invalidates', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([
      { ...PENDING, suggested_config_schema: { type: 'object', properties: { a: { type: 'string' } } } },
    ]);
    fn(api.editAgentTypeProposal).mockResolvedValue({ ...PENDING, reason: 'updated' });
    const { qc } = renderPage();
    const invalidateSpy = vi.spyOn(qc, 'invalidateQueries');
    const user = userEvent.setup();

    await waitFor(() => expect(screen.getByTestId('atp-edit-open')).toBeInTheDocument());
    await user.click(screen.getByTestId('atp-edit-open'));

    // Dialog prefills reason from the proposal.
    const reason = await screen.findByTestId('atp-edit-reason') as HTMLTextAreaElement;
    expect(reason.value).toBe('Need a custom fetcher');
    const schema = screen.getByTestId('atp-edit-schema') as HTMLTextAreaElement;
    expect(schema.value).toContain('"properties"');

    // Edit + save → PATCH called with parsed body.
    await user.clear(reason);
    await user.type(reason, 'Updated reason');
    await user.click(screen.getByTestId('atp-edit-save'));

    await waitFor(() => expect(api.editAgentTypeProposal).toHaveBeenCalledWith('p1', {
      reason: 'Updated reason',
      suggested_config_schema: { type: 'object', properties: { a: { type: 'string' } } },
    }));
    await waitFor(() => expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['agent-type-proposals'] }));
  });

  it('withdraw confirm calls the API and invalidates', async () => {
    fn(api.listAgentTypeProposals).mockResolvedValue([PENDING]);
    fn(api.withdrawAgentTypeProposal).mockResolvedValue({ ...PENDING, status: 'withdrawn' });
    const { qc } = renderPage();
    const invalidateSpy = vi.spyOn(qc, 'invalidateQueries');
    const user = userEvent.setup();

    await waitFor(() => expect(screen.getByTestId('atp-withdraw-open')).toBeInTheDocument());
    await user.click(screen.getByTestId('atp-withdraw-open'));
    await user.click(await screen.findByTestId('atp-withdraw-confirm'));

    await waitFor(() => expect(api.withdrawAgentTypeProposal).toHaveBeenCalledWith('p1'));
    await waitFor(() => expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['agent-type-proposals'] }));
  });

  it('detail dialog renders the DiffViewer (existing config vs proposed) + history timeline', async () => {
    const proposalWithHistory: AgentTypeProposal = {
      ...PENDING,
      proposed_id: 'fetch',
      suggested_config_schema: { type: 'object', properties: { newField: { type: 'number' } } },
      history: [
        { action: 'proposed', by: 'an_user', at: new Date().toISOString() },
        { action: 'edited', by: 'an_user', at: new Date().toISOString(), fields: ['reason'] },
      ],
    };
    fn(api.listAgentTypeProposals).mockResolvedValue([proposalWithHistory]);
    fn(api.getAgentTypeProposal).mockResolvedValue({
      proposal: proposalWithHistory,
      existing_archetype: {
        display_name: 'Fetcher',
        config_schema: { type: 'object', properties: { url: { type: 'string' } } },
        delegation_level: 1,
        default_tools: ['http_fetch'],
      },
    });
    const user = userEvent.setup();
    renderPage();

    await waitFor(() => expect(screen.getByTestId('atp-row-detail')).toBeInTheDocument());
    await user.click(screen.getByTestId('atp-row-detail'));

    const dialog = await screen.findByTestId('atp-detail-dialog');
    expect(dialog).toBeInTheDocument();
    await waitFor(() => expect(api.getAgentTypeProposal).toHaveBeenCalledWith('p1'));

    // Diff shows BOTH the existing (before) and proposed (after) schema content.
    const diff = await screen.findByTestId('atp-detail-diff');
    await waitFor(() => expect(diff).toHaveTextContent('"url"'));        // existing/before
    expect(diff).toHaveTextContent('"newField"');                       // proposed/after

    // Existing-archetype metadata header.
    expect(screen.getByTestId('atp-detail-existing-meta')).toHaveTextContent('Fetcher');

    // History timeline renders an entry per history action.
    const history = screen.getByTestId('atp-detail-history');
    expect(within(history).getByTestId('atp-history-proposed')).toBeInTheDocument();
    expect(within(history).getByTestId('atp-history-edited')).toBeInTheDocument();
  });

  it('detail dialog for a brand-new id shows the brand-new hint (before = empty)', async () => {
    const brandNew = { ...PENDING, proposed_id: 'totally_new' };
    fn(api.listAgentTypeProposals).mockResolvedValue([brandNew]);
    fn(api.getAgentTypeProposal).mockResolvedValue({ proposal: brandNew, existing_archetype: null });
    const user = userEvent.setup();
    renderPage();

    await waitFor(() => expect(screen.getByTestId('atp-row-detail')).toBeInTheDocument());
    await user.click(screen.getByTestId('atp-row-detail'));

    await screen.findByTestId('atp-detail-dialog');
    await waitFor(() => expect(screen.getByTestId('atp-detail-brandnew')).toBeInTheDocument());
    // No existing-archetype metadata header when there is no archetype.
    expect(screen.queryByTestId('atp-detail-existing-meta')).not.toBeInTheDocument();
  });
});
