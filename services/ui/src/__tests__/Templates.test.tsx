import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, within, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

// Mock framer-motion to a passthrough so layout/animation variants don't interfere
// with synchronous rendering of the gallery grid. Forward all DOM-safe props
// (className, data-testid, onClick, children…) but drop motion-only props.
vi.mock('framer-motion', async () => {
  const React = await import('react');
  const MOTION_PROPS = new Set(['variants', 'initial', 'animate', 'exit', 'whileHover', 'whileTap', 'whileInView', 'transition', 'layout', 'layoutId', 'drag']);
  const passthrough = (tag: string) =>
    ({ children, ...rest }: Record<string, unknown>) => {
      const domProps: Record<string, unknown> = {};
      for (const k of Object.keys(rest)) if (!MOTION_PROPS.has(k)) domProps[k] = rest[k];
      return React.createElement(tag, domProps, children as React.ReactNode);
    };
  return {
    motion: new Proxy({}, { get: (_t, tag: string) => passthrough(tag) }),
  };
});

const navigateSpy = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return { ...actual, useNavigate: () => navigateSpy };
});

vi.mock('@/lib/api', () => ({
  api: {
    workflows: vi.fn(),
    workflow: vi.fn(),
    cloneWorkflow: vi.fn(),
    deleteWorkflow: vi.fn(),
    listDepartments: vi.fn(),
  },
}));

// Toast is fire-and-forget; stub so success/error handlers can run without a portal.
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { api } from '@/lib/api';
import { toast } from 'sonner';
import Templates from '@/pages-next/Templates';

type AnyFn = ReturnType<typeof vi.fn>;

const DEPARTMENTS = [
  { slug: 'finance', name: 'Finance', icon: 'DollarSign', domain: 'finance', domain_filters: ['finance', 'tax'], display_order: 1, status: 'active' },
  { slug: 'hr', name: 'HR', icon: 'Users', domain: 'hr', domain_filters: ['hr'], display_order: 2, status: 'active' },
  // A dept with an unknown icon → falls back to Folder; no curated i18n key → uses DB name.
  { slug: 'logistics', name: 'Logistics', icon: 'NotAnIcon', domain: 'logistics', domain_filters: ['logistics'], display_order: 3, status: 'active' },
];

const WORKFLOWS = [
  { id: 'wf_a', name: 'Alpha Recon', version: '1', description: 'finance reconcile', domain: 'finance.tax', runs_this_month: 80, step_count: 3, input_count: 2 },
  { id: 'wf_b', name: 'Beta Payroll', version: '2', description: 'pay people', domain: 'hr.payroll', runs_this_month: 5, step_count: 1, input_count: 1 },
  { id: 'wf_c', name: 'Gamma Shipping', version: '1', description: 'move boxes', domain: 'logistics.shipping', runs_this_month: 20, step_count: 2, input_count: 0 },
];

function wrapper() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter>{children}</MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

function renderTemplates() {
  return render(<Templates />, { wrapper: wrapper() });
}

beforeEach(() => {
  vi.clearAllMocks();
  navigateSpy.mockReset();
  localStorage.clear();
  // Phase-2: filtering + sorting are SERVER-SIDE. The mock SIMULATES the server —
  // it applies q / domains / trigger / sort from the query params to the fixture — so
  // the behavioural assertions below (dept filter, search, sort) validate that the FE
  // sends the right params AND renders the server's filtered slice.
  (api.workflows as AnyFn).mockImplementation(async (params: Record<string, unknown> = {}) => {
    let list = [...WORKFLOWS];
    const q = typeof params.q === 'string' ? params.q.toLowerCase() : '';
    if (q) list = list.filter((w) =>
      w.name.toLowerCase().includes(q) ||
      (w.description ?? '').toLowerCase().includes(q) ||
      (w.domain ?? '').toLowerCase().includes(q));
    if (typeof params.domains === 'string' && params.domains) {
      const doms = params.domains.split(',').map((d) => d.toLowerCase());
      list = list.filter((w) => doms.some((d) => (w.domain ?? '').toLowerCase().includes(d)));
    }
    if (params.trigger === 'scheduled') list = list.filter((w) => w.id === 'wf_a');
    if (params.trigger === 'manual') list = list.filter((w) => w.id !== 'wf_a');
    if (params.sort === 'name_asc') list = [...list].sort((a, b) => a.name.localeCompare(b.name));
    if (params.sort === 'name_desc') list = [...list].sort((a, b) => b.name.localeCompare(a.name));
    return { items: list, total: list.length };
  });
  (api.listDepartments as AnyFn).mockResolvedValue(DEPARTMENTS);
  // detail fetch per card (TemplateCardV2) — echoes a scheduled flag for wf_a.
  (api.workflow as AnyFn).mockImplementation(async (id: string) => ({
    ...WORKFLOWS.find((w) => w.id === id),
    is_scheduled: id === 'wf_a',
    inputs: id === 'wf_a' ? [{ name: 'period', type: 'string', required: true, description: 'the month' }] : [],
    steps: id === 'wf_a' ? [{ id: 's1', title: 'Fetch' }, { id: 's2', capability: 'reconcile' }] : [],
  }));
  (api.cloneWorkflow as AnyFn).mockResolvedValue({ id: 'wf_clone', name: 'x' });
  (api.deleteWorkflow as AnyFn).mockResolvedValue({});
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('Templates page', () => {
  it('renders the gallery of workflows from api.workflows', async () => {
    renderTemplates();
    expect(await screen.findByText('Alpha Recon')).toBeInTheDocument();
    expect(screen.getByText('Beta Payroll')).toBeInTheDocument();
    expect(screen.getByText('Gamma Shipping')).toBeInTheDocument();
    expect(api.workflows).toHaveBeenCalledWith(
      expect.objectContaining({ page: 1, page_size: 12, sort: 'name_asc' }),
    );
  });

  it('renders department tabs from the DB catalog (all + 3 depts)', async () => {
    renderTemplates();
    await screen.findByText('Alpha Recon');
    const tabs = screen.getAllByTestId('dept-tab');
    // "all" + finance + hr + logistics
    expect(tabs).toHaveLength(4);
    // humanized fallback name for a dept with no curated i18n key
    expect(screen.getByText('Logistics')).toBeInTheDocument();
  });

  it('filters by department tab (dept→domain filter from DB filters)', async () => {
    const user = userEvent.setup();
    renderTemplates();
    await screen.findByText('Alpha Recon');

    // Click the HR tab — only Beta Payroll matches domain "hr"
    const hrTab = screen.getByRole('button', { name: /HR/ });
    await user.click(hrTab);

    await waitFor(() => expect(screen.queryByText('Alpha Recon')).not.toBeInTheDocument());
    expect(screen.getByText('Beta Payroll')).toBeInTheDocument();
    expect(screen.queryByText('Gamma Shipping')).not.toBeInTheDocument();
  });

  it('free-text search narrows the current page', async () => {
    renderTemplates();
    await screen.findByText('Alpha Recon');

    // fireEvent.change sets the whole value at once — userEvent.type can drop
    // characters because each keystroke re-renders the controlled gallery.
    const search = screen.getByPlaceholderText(enMessages['templates.searchPlaceholder']);
    fireEvent.change(search, { target: { value: 'gamma' } });

    await waitFor(() => expect(screen.queryByText('Alpha Recon')).not.toBeInTheDocument());
    expect(screen.getByText('Gamma Shipping')).toBeInTheDocument();
  });

  it('shows the empty state when a search matches nothing', async () => {
    renderTemplates();
    await screen.findByText('Alpha Recon');

    fireEvent.change(screen.getByPlaceholderText(enMessages['templates.searchPlaceholder']), { target: { value: 'zzzznomatch' } });
    expect(await screen.findByText(enMessages['templates.empty.title'])).toBeInTheDocument();
  });

  it('sort: switching to "Name Z→A" reverses ordering of cards', async () => {
    const user = userEvent.setup();
    renderTemplates();
    await screen.findByText('Alpha Recon');

    const cardsAsc = screen.getAllByTestId('workflow-card');
    expect(within(cardsAsc[0]).getByText('Alpha Recon')).toBeInTheDocument();

    await user.click(screen.getByLabelText('Sort order'));
    await user.click(await screen.findByRole('option', { name: 'Name Z→A' }));

    await waitFor(() => {
      const cardsDesc = screen.getAllByTestId('workflow-card');
      expect(within(cardsDesc[0]).getByText('Gamma Shipping')).toBeInTheDocument();
    });
  });

  it('toggles compact view and persists the choice to localStorage', async () => {
    const user = userEvent.setup();
    renderTemplates();
    await screen.findByText('Alpha Recon');

    await user.click(screen.getByLabelText('Compact view'));
    await waitFor(() => expect(localStorage.getItem('templates.viewMode')).toBe('compact'));
    // Compact rows still show the workflow name.
    expect(screen.getByText('Alpha Recon')).toBeInTheDocument();

    await user.click(screen.getByLabelText('Card view'));
    await waitFor(() => expect(localStorage.getItem('templates.viewMode')).toBe('card'));
  });

  it('compact view: run / clone / delete row actions invoke the right handlers', async () => {
    // Pre-set compact mode so the WorkflowCompactList renders on mount.
    localStorage.setItem('templates.viewMode', 'compact');
    vi.spyOn(window, 'prompt').mockReturnValue('Compact Clone');
    renderTemplates();
    await screen.findByText('Alpha Recon');

    // Each compact row exposes a Start button + clone/delete icon buttons. Scope to
    // the row that holds "Alpha Recon" (wf_a).
    const nameSpan = screen.getByText('Alpha Recon');
    const row = nameSpan.closest('div.grid') as HTMLElement;
    expect(row).not.toBeNull();

    // Run → navigates to the run route.
    fireEvent.click(within(row).getByRole('button', { name: new RegExp(enMessages['templates.action.start'], 'i') }));
    await waitFor(() => expect(navigateSpy).toHaveBeenCalledWith('/workflows/wf_a/run'));

    // Clone → api.cloneWorkflow with the prompted name.
    fireEvent.click(within(row).getByLabelText(enMessages['templates.action.clone']));
    await waitFor(() => expect(api.cloneWorkflow).toHaveBeenCalledWith('wf_a', 'Compact Clone'));

    // Delete → opens the ConfirmDialog; confirm inside it → api.deleteWorkflow.
    fireEvent.click(within(row).getByLabelText(enMessages['templates.action.delete']));
    const delDialog = await screen.findByRole('dialog');
    fireEvent.click(within(delDialog).getByRole('button', { name: enMessages['templates.action.delete'] }));
    await waitFor(() => expect(api.deleteWorkflow).toHaveBeenCalledWith('wf_a'));
  });

  // NOTE: the icon-only card actions are clicked via fireEvent — userEvent's
  // pointer sequence does not reach the handler through the Button/Slot wrapper
  // under jsdom (the click itself fires fine via fireEvent).
  it('clone via card prompt calls api.cloneWorkflow and toasts success', async () => {
    const promptSpy = vi.spyOn(window, 'prompt').mockReturnValue('My Clone');
    renderTemplates();
    await screen.findByText('Alpha Recon');

    const card = screen.getAllByTestId('workflow-card')[0];
    fireEvent.click(within(card).getByLabelText(enMessages['templates.action.clone']));

    expect(promptSpy).toHaveBeenCalled();
    await waitFor(() => expect(api.cloneWorkflow).toHaveBeenCalledWith('wf_a', 'My Clone'));
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
  });

  it('clone is skipped when the prompt is cancelled (returns null)', async () => {
    vi.spyOn(window, 'prompt').mockReturnValue(null);
    renderTemplates();
    await screen.findByText('Alpha Recon');

    const card = screen.getAllByTestId('workflow-card')[0];
    fireEvent.click(within(card).getByLabelText(enMessages['templates.action.clone']));

    expect(api.cloneWorkflow).not.toHaveBeenCalled();
  });

  it('delete via card ConfirmDialog calls api.deleteWorkflow', async () => {
    renderTemplates();
    await screen.findByText('Alpha Recon');

    const card = screen.getAllByTestId('workflow-card')[0];
    fireEvent.click(within(card).getByLabelText(enMessages['templates.action.delete']));

    // The native confirm() was replaced by a styled ConfirmDialog — confirm inside it.
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: enMessages['templates.action.delete'] }));

    await waitFor(() => expect(api.deleteWorkflow).toHaveBeenCalledWith('wf_a'));
  });

  it('delete invalidates BOTH workflows and teams caches (delete-desync fix)', async () => {
    const spy = vi.spyOn(QueryClient.prototype, 'invalidateQueries');
    renderTemplates();
    await screen.findByText('Alpha Recon');

    const card = screen.getAllByTestId('workflow-card')[0];
    fireEvent.click(within(card).getByLabelText(enMessages['templates.action.delete']));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: enMessages['templates.action.delete'] }));

    await waitFor(() => expect(api.deleteWorkflow).toHaveBeenCalledWith('wf_a'));
    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith({ queryKey: ['workflows'] });
      expect(spy).toHaveBeenCalledWith({ queryKey: ['teams'] });
    });
    spy.mockRestore();
  });

  it('delete is cancelled from the ConfirmDialog (deleteWorkflow not called)', async () => {
    renderTemplates();
    await screen.findByText('Alpha Recon');

    const card = screen.getAllByTestId('workflow-card')[0];
    fireEvent.click(within(card).getByLabelText(enMessages['templates.action.delete']));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: enMessages['common.cancel'] }));

    expect(api.deleteWorkflow).not.toHaveBeenCalled();
  });

  it('renders the schedule badge from the detail fetch (scheduled for wf_a)', async () => {
    renderTemplates();
    await screen.findByText('Alpha Recon');
    // The eager detail query resolves is_scheduled=true for wf_a.
    const badges = await screen.findAllByTestId('tc-schedule-badge');
    expect(badges.length).toBeGreaterThan(0);
    expect(screen.getByText(enMessages['team_creation.templates.scheduled_badge'])).toBeInTheDocument();
  });

  it('opens the detail dialog and lists inputs + steps', async () => {
    renderTemplates();
    await screen.findByText('Alpha Recon');

    const card = screen.getAllByTestId('workflow-card')[0];
    // The "n inputs · m steps" trigger is a button inside the card.
    const trigger = within(card).getByRole('button', { name: /input/i });
    fireEvent.click(trigger);

    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('period')).toBeInTheDocument();
    expect(within(dialog).getByText('Fetch')).toBeInTheDocument();
  });

  it('renders an error state with retry when api.workflows rejects', async () => {
    (api.workflows as AnyFn).mockRejectedValueOnce(new Error('boom'));
    const user = userEvent.setup();
    renderTemplates();
    expect(await screen.findByText(/boom/)).toBeInTheDocument();

    // Retry resolves on the next call.
    (api.workflows as AnyFn).mockResolvedValueOnce({ items: WORKFLOWS, total: WORKFLOWS.length });
    const retry = screen.getByRole('button', { name: /retry|thử lại/i });
    await user.click(retry);
    expect(await screen.findByText('Alpha Recon')).toBeInTheDocument();
  });
});
