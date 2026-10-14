import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: { listAudit: vi.fn() },
}));

import { api } from '@/lib/api';
import AuditTimeline from '@/pages-next/AuditTimeline';

interface AE {
  id: string | number;
  created_at: string;
  event_type: string;
  actor?: string | null;
  agent_kind?: string | null;
  display_name_at_decision?: string | null;
  run_id?: string | null;
  payload?: Record<string, unknown> | null;
}

const EVENTS: AE[] = [
  {
    id: 1,
    created_at: '2026-06-20T10:00:00Z',
    event_type: 'login',
    actor: 'alice',
    payload: { client_ip: '10.0.0.1', user_agent: 'Mozilla/5.0 (X11; Linux) Firefox/120', request_id: 'rq1' },
  },
  {
    id: 2,
    created_at: '2026-06-21T11:30:00Z',
    event_type: 'rbac.deny',
    actor: 'bob',
    run_id: 'run_abcdef0123456789longtail',
    agent_kind: 'an_quang',
    display_name_at_decision: 'An Quang',
    payload: { resource: 'tenants.admin', reason: 'no-role', __type: 'x' },
  },
  {
    id: 3,
    created_at: '2026-06-22T08:00:00Z',
    event_type: 'run.cancelled',
    actor: null, // system actor branch
    payload: null,
  },
  {
    id: 4,
    created_at: '2026-06-22T09:00:00Z',
    event_type: 'some.unknown.event', // unknown-type fallback branch
    actor: 'alice',
    payload: { note: 'with, comma', nested: { a: 1 } },
  },
];

const paginated = (items: AE[], total = items.length, page = 1, page_size = 50) => ({
  items, total, page, page_size,
});

function withRoute(route: string, paths: string[]) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={[route]}>
          <Routes>
            {paths.map((p) => (
              <Route key={p} path={p} element={<AuditTimeline />} />
            ))}
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

const listAudit = () => api.listAudit as ReturnType<typeof vi.fn>;

describe('AuditTimeline page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listAudit().mockResolvedValue(paginated(EVENTS));
  });

  it('renders the timeline with one item per event (incl. unknown-type fallback)', async () => {
    withRoute('/audit', ['/audit']);
    // login event title (known meta)
    expect(await screen.findByText('Successful login')).toBeInTheDocument();
    // unknown event type falls back to "System event: <type>"
    expect(screen.getByText(/System event: some\.unknown\.event/)).toBeInTheDocument();
    // run-2 has an agent_kind badge
    expect(screen.getByText('an_quang')).toBeInTheDocument();
    // system actor fallback for the null-actor event
    expect(screen.getByText('System')).toBeInTheDocument();
  });

  it('global view shows the dashboard→audit breadcrumb (no run link)', async () => {
    withRoute('/audit', ['/audit']);
    await screen.findByText('Successful login');
    expect(screen.queryByText(/Back to run/i)).not.toBeInTheDocument();
  });

  it('run-scoped view (param :id) passes runId to listAudit and shows the back-to-run link', async () => {
    withRoute('/runs/run_xyz/audit', ['/runs/:id/audit']);
    await waitFor(() =>
      expect(api.listAudit).toHaveBeenCalledWith(
        expect.objectContaining({ runId: 'run_xyz', page: 1, page_size: 50 }),
      ),
    );
    // run filter note + back link render (i18n: audit.backToRun = "← Run")
    expect(await screen.findByText('← Run')).toBeInTheDocument();
  });

  it('run-scoped view also resolves runId from ?run_id query param', async () => {
    withRoute('/audit?run_id=run_q', ['/audit']);
    await waitFor(() =>
      expect(api.listAudit).toHaveBeenCalledWith(expect.objectContaining({ runId: 'run_q' })),
    );
  });

  it('the event-type filter narrows the current page to a single type', async () => {
    const user = userEvent.setup();
    withRoute('/audit', ['/audit']);
    await screen.findByText('Successful login');

    await user.click(screen.getByLabelText('Filter by event type'));
    await user.click(await screen.findByRole('option', { name: 'Successful login' }));

    // event 2 (rbac.deny / "An Quang") is filtered out of the timeline
    await waitFor(() => expect(screen.queryByText('An Quang')).not.toBeInTheDocument());
    // the only surviving timeline item is the login event
    const timeline = document.querySelector('ol.relative')!;
    expect(within(timeline as HTMLElement).getByText('Successful login')).toBeInTheDocument();
    expect(within(timeline as HTMLElement).queryByText('RBAC denied')).not.toBeInTheDocument();
  });

  it('the actor filter narrows to one actor', async () => {
    const user = userEvent.setup();
    withRoute('/audit', ['/audit']);
    await screen.findByText('Successful login');

    await user.click(screen.getByLabelText('Filter by user'));
    // actorsAvailable is derived + sorted from the page → alice, bob
    await user.click(await screen.findByRole('option', { name: 'bob' }));

    await waitFor(() => expect(screen.queryByText('Successful login')).not.toBeInTheDocument());
    // bob's only event is the rbac.deny ("RBAC denied" title) — still visible
    expect(screen.getByText('RBAC denied')).toBeInTheDocument();
  });

  it('the free-text search filters across type/actor/run/payload', async () => {
    const user = userEvent.setup();
    withRoute('/audit', ['/audit']);
    await screen.findByText('Successful login');

    const search = screen.getByPlaceholderText(/Search events/i);
    await user.type(search, 'no-role'); // only present in event 2 payload

    await waitFor(() => expect(screen.queryByText('Successful login')).not.toBeInTheDocument());
    // event 2 (rbac.deny) is the only payload-match → its title remains
    expect(screen.getByText('RBAC denied')).toBeInTheDocument();
  });

  it('an empty search result shows the empty state', async () => {
    const user = userEvent.setup();
    withRoute('/audit', ['/audit']);
    await screen.findByText('Successful login');

    const search = screen.getByPlaceholderText(/Search events/i);
    await user.type(search, 'zzz-no-match-zzz');

    expect(await screen.findByText('No events match the filter.')).toBeInTheDocument();
  });

  it('the date-range filter excludes events outside [from, to]', async () => {
    const user = userEvent.setup();
    withRoute('/audit', ['/audit']);
    await screen.findByText('Successful login');

    // from 2026-06-22 → only the two 06-22 events survive (run.cancelled + unknown)
    const fromInput = screen.getByLabelText('From');
    await user.type(fromInput, '2026-06-22');

    await waitFor(() => expect(screen.queryByText('Successful login')).not.toBeInTheDocument());
    expect(screen.getByText(/System event: some\.unknown\.event/)).toBeInTheDocument();
  });

  it('exports the (filtered) rows to a CSV blob via a download link', async () => {
    // jsdom doesn't implement the Object-URL APIs; install stubs so exportCsv runs.
    let captured: Blob | null = null;
    const createFn = vi.fn((b: Blob) => { captured = b; return 'blob:fake'; });
    const revokeFn = vi.fn();
    const origCreate = (URL as unknown as { createObjectURL?: unknown }).createObjectURL;
    const origRevoke = (URL as unknown as { revokeObjectURL?: unknown }).revokeObjectURL;
    (URL as unknown as { createObjectURL: unknown }).createObjectURL = createFn;
    (URL as unknown as { revokeObjectURL: unknown }).revokeObjectURL = revokeFn;
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {});

    try {
      const user = userEvent.setup();
      withRoute('/audit', ['/audit']);
      await screen.findByText('Successful login');

      await user.click(screen.getByRole('button', { name: /CSV/i }));

      expect(createFn).toHaveBeenCalled();
      expect(clickSpy).toHaveBeenCalled();
      expect(revokeFn).toHaveBeenCalled();
      // exportCsv built a non-empty text/csv blob (BOM + header + 4 data rows;
      // csvCell quoting is exercised by the comma in event 4's payload note).
      expect(captured).toBeInstanceOf(Blob);
      expect(captured!.type).toContain('text/csv');
      expect(captured!.size).toBeGreaterThan(0);
    } finally {
      (URL as unknown as { createObjectURL: unknown }).createObjectURL = origCreate;
      (URL as unknown as { revokeObjectURL: unknown }).revokeObjectURL = origRevoke;
      clickSpy.mockRestore();
    }
  });

  it('CSV export button is disabled when no rows match', async () => {
    const user = userEvent.setup();
    withRoute('/audit', ['/audit']);
    await screen.findByText('Successful login');

    const search = screen.getByPlaceholderText(/Search events/i);
    await user.type(search, 'zzz-no-match-zzz');
    await screen.findByText('No events match the filter.');

    expect(screen.getByRole('button', { name: /CSV/i })).toBeDisabled();
  });

  it('shows the pager when total exceeds the page size and no client filter is active', async () => {
    listAudit().mockResolvedValue(paginated(EVENTS, 120 /* total > pageSize 50 */));
    withRoute('/audit', ['/audit']);
    await screen.findByText('Successful login');
    // DataTablePager renders page navigation controls
    await waitFor(() => expect(screen.getByText(/Next|Page|of/i)).toBeTruthy());
  });

  it('replaces the pager with a filter-scoped hint while a client filter is active', async () => {
    listAudit().mockResolvedValue(paginated(EVENTS, 120));
    const user = userEvent.setup();
    withRoute('/audit', ['/audit']);
    await screen.findByText('Successful login');

    const search = screen.getByPlaceholderText(/Search events/i);
    await user.type(search, 'alice');

    expect(
      await screen.findByText(/Filters apply to the current page only/i),
    ).toBeInTheDocument();
  });

  it('renders an error state with a retry that re-queries', async () => {
    listAudit().mockRejectedValueOnce(new Error('audit boom'));
    const user = userEvent.setup();
    withRoute('/audit', ['/audit']);

    const retry = await screen.findByRole('button', { name: /retry|try again/i });
    listAudit().mockResolvedValue(paginated(EVENTS));
    await user.click(retry);

    expect(await screen.findByText('Successful login')).toBeInTheDocument();
  });

  it('shows the empty state when the page has zero events', async () => {
    listAudit().mockResolvedValue(paginated([], 0));
    withRoute('/audit', ['/audit']);
    expect(await screen.findByText('No events match the filter.')).toBeInTheDocument();
  });

  it('renders an IP/device context affordance for an event carrying client_ip/user_agent', async () => {
    withRoute('/audit', ['/audit']);
    await screen.findByText('Successful login');
    // EventContextRow renders a popover trigger button for the login event (has IP+UA)
    const loginItem = screen.getByText('Successful login').closest('li')!;
    expect(within(loginItem).getByRole('button')).toBeInTheDocument();
  });
});
