import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import { DataTable, DataTablePager } from '@/components/foundation';
import type { Column } from '@/components/foundation/DataTable';

// ─── api.ts helpers: build page/page_size via qs + return Paginated<T> ────────

const mockCall = vi.fn();
vi.mock('@/lib/api-errors', () => ({ ApiError: class extends Error {} }));

// Intercept the fetch layer so we can assert the URL the helpers build. The api
// module's `call` ultimately uses fetch; we stub fetch and return an envelope.
beforeEach(() => {
  vi.clearAllMocks();
  mockCall.mockReset();
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    mockCall(url);
    return {
      ok: true,
      status: 200,
      headers: { get: () => 'application/json' },
      json: async () => ({ items: [], page: 2, page_size: 5, total: 0 }),
      text: async () => JSON.stringify({ items: [], page: 2, page_size: 5, total: 0 }),
    } as unknown as Response;
  }));
});

describe('api pagination helpers', () => {
  it('listRuns builds ?page=&page_size= and returns a Paginated<Run>', async () => {
    const { api } = await import('@/lib/api');
    const res = await api.listRuns({ page: 2, page_size: 5 });
    const calledUrl = mockCall.mock.calls.at(-1)?.[0] as string;
    expect(calledUrl).toContain('/runs');
    expect(calledUrl).toContain('page=2');
    expect(calledUrl).toContain('page_size=5');
    // Typed envelope round-trips.
    expect(res.page).toBe(2);
    expect(res.page_size).toBe(5);
    expect(Array.isArray(res.items)).toBe(true);
    expect(typeof res.total).toBe('number');
  });

  it('workflows + listAudit build the page query', async () => {
    const { api } = await import('@/lib/api');
    await api.workflows({ page: 3, page_size: 10 });
    expect(mockCall.mock.calls.at(-1)?.[0]).toContain('/workflows');
    expect(mockCall.mock.calls.at(-1)?.[0]).toContain('page=3');
    expect(mockCall.mock.calls.at(-1)?.[0]).toContain('page_size=10');

    await api.listAudit({ page: 1, page_size: 50, runId: 'run_abc' });
    const auditUrl = mockCall.mock.calls.at(-1)?.[0] as string;
    expect(auditUrl).toContain('/audit');
    expect(auditUrl).toContain('page=1');
    expect(auditUrl).toContain('page_size=50');
    expect(auditUrl).toContain('run_id=run_abc');
  });

  it('teamList unwraps the nested envelope into Paginated<draft>', async () => {
    // Override fetch to return the {ok, data, page, page_size, total} shape.
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      status: 200,
      headers: { get: () => 'application/json' },
      json: async () => ({ ok: true, data: [{ session_id: 'ts_1' }], page: 2, page_size: 4, total: 6 }),
      text: async () => '',
    } as unknown as Response)));
    const { api } = await import('@/lib/api');
    const res = await api.teamList({ page: 2, page_size: 4 });
    expect(res.items).toEqual([{ session_id: 'ts_1' }]);
    expect(res.page).toBe(2);
    expect(res.page_size).toBe(4);
    expect(res.total).toBe(6);
  });
});

// ─── DataTable pager ─────────────────────────────────────────────────────────

function wrap(node: React.ReactNode) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {node}
    </IntlProvider>
  );
}

describe('DataTablePager', () => {
  it('fires onPageChange with the next/prev page', async () => {
    const onPageChange = vi.fn();
    render(wrap(<DataTablePager page={2} pageSize={5} total={30} onPageChange={onPageChange} />));
    await userEvent.click(screen.getByTestId('datatable-next'));
    expect(onPageChange).toHaveBeenCalledWith(3);
    await userEvent.click(screen.getByTestId('datatable-prev'));
    expect(onPageChange).toHaveBeenCalledWith(1);
  });

  it('disables prev on page 1', async () => {
    const onPageChange = vi.fn();
    render(wrap(<DataTablePager page={1} pageSize={5} total={30} onPageChange={onPageChange} />));
    const prev = screen.getByTestId('datatable-prev');
    expect(prev).toBeDisabled();
    await userEvent.click(prev);
    expect(onPageChange).not.toHaveBeenCalled();
  });

  it('disables next on the last page', async () => {
    const onPageChange = vi.fn();
    // total=30, pageSize=5 → last page is 6.
    render(wrap(<DataTablePager page={6} pageSize={5} total={30} onPageChange={onPageChange} />));
    const next = screen.getByTestId('datatable-next');
    expect(next).toBeDisabled();
    await userEvent.click(next);
    expect(onPageChange).not.toHaveBeenCalled();
  });

  it('renders the editable "page / total" control', () => {
    render(wrap(<DataTablePager page={2} pageSize={5} total={30} onPageChange={() => {}} />));
    // The pager is now an editable page <input> (value = current page) plus a
    // sibling "/ lastPage (total)" span — no longer a static "Page X of Y" string.
    const input = screen.getByTestId('datatable-page-of') as HTMLInputElement;
    expect(input).toHaveValue(2);                 // current page
    expect(input).toHaveAttribute('aria-label', 'Page');
    expect(input).toHaveAttribute('max', '6');    // ceil(30/5) = last page
    // The total-pages + total-rows readout sits beside the input.
    const readout = input.parentElement;
    expect(readout?.textContent).toContain('6');  // last page
    expect(readout?.textContent).toContain('30'); // total rows
  });
});

// ─── A page consuming Paginated renders the pager ────────────────────────────

interface Row { id: string; name: string }

describe('DataTable with pagination prop', () => {
  const columns: Column<Row>[] = [{ key: 'name', label: 'Name' }];

  it('renders the footer pager when pagination is provided', () => {
    const rows: Row[] = [{ id: 'a', name: 'Alpha' }, { id: 'b', name: 'Beta' }];
    render(wrap(
      <DataTable
        columns={columns}
        data={rows}
        pagination={{ page: 1, pageSize: 2, total: 10, onPageChange: () => {} }}
      />,
    ));
    expect(screen.getByTestId('datatable-next')).toBeInTheDocument();
    expect(screen.getByTestId('datatable-prev')).toBeInTheDocument();
    // Next enabled (10 rows / 2 per page = 5 pages, on page 1).
    expect(screen.getByTestId('datatable-next')).not.toBeDisabled();
  });

  it('keeps the pager visible on an empty page (beyond last)', () => {
    render(wrap(
      <DataTable
        columns={columns}
        data={[]}
        emptyState={<div>nothing here</div>}
        pagination={{ page: 9, pageSize: 5, total: 12, onPageChange: () => {} }}
      />,
    ));
    // Empty state shows in the body, AND the pager is still there so the user can go back.
    expect(screen.getByText('nothing here')).toBeInTheDocument();
    expect(screen.getByTestId('datatable-prev')).toBeInTheDocument();
  });
});
