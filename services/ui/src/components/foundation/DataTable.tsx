import { useState, useEffect, type ReactNode } from 'react';
import { useIntl } from 'react-intl';
import { cn } from '@/lib/utils';
import { ChevronUp, ChevronDown } from 'lucide-react';
import {
  Pagination,
  PaginationContent,
  PaginationItem,
  PaginationNext,
  PaginationPrevious,
} from '@/components/ui/pagination';

export interface Column<T> {
  key: string;
  label: string;
  sortable?: boolean;
  render?: (row: T) => ReactNode;
}

/**
 * Optional CONTROLLED server-side pagination. When all four are provided the
 * DataTable renders a footer pager (prev/next + "page X of Y"); `onPageChange`
 * is fired with the requested 1-based page (the page lives in the parent + its
 * react-query key, so the table only displays the current server page — it does
 * NOT slice client-side). Omit them and the table is unpaginated (back-compat).
 */
export interface DataTablePaginationProps {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
  /** Greys the pager while a page transition is in flight (keepPreviousData). */
  isFetching?: boolean;
}

export interface DataTableProps<T> {
  columns: Column<T>[];
  data: T[];
  sortable?: boolean;
  stickyHeader?: boolean;
  emptyState?: ReactNode;
  className?: string;
  onRowClick?: (row: T) => void;
  /** Optional server-driven pagination. See DataTablePaginationProps. */
  pagination?: DataTablePaginationProps;
}

/**
 * Generic data table with sorting and sticky header support.
 * @example <DataTable columns={[{key:'name',label:'Name',sortable:true}]} data={items} />
 */
export function DataTable<T extends object>({
  columns,
  data,
  sortable = false,
  stickyHeader = false,
  emptyState,
  className,
  onRowClick,
  pagination,
}: DataTableProps<T>) {
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');

  const handleSort = (key: string) => {
    if (sortKey === key) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(key);
      setSortDir('asc');
    }
  };

  const sorted = sortKey
    ? [...data].sort((a, b) => {
        const av = (a as Record<string, unknown>)[sortKey], bv = (b as Record<string, unknown>)[sortKey];
        const cmp = (av as string) < (bv as string) ? -1 : (av as string) > (bv as string) ? 1 : 0;
        return sortDir === 'asc' ? cmp : -cmp;
      })
    : data;

  // Unpaginated + empty → show the empty state (back-compat). With a pagination
  // context we keep the pager visible even on an empty page (e.g. beyond last)
  // so the user can navigate back; the empty state renders in the table body.
  if (!data.length && emptyState && !pagination) return <>{emptyState}</>;

  return (
    <div className={cn('overflow-auto', className)}>
      {!data.length && emptyState ? (
        <div>{emptyState}</div>
      ) : (
      <table className="w-full border-collapse text-[14px] leading-[1.55]">
        <thead>
          <tr>
            {columns.map((col) => (
              <th
                key={col.key}
                className={cn(
                  'text-left text-[11px] leading-[1.4] font-medium tracking-[0.04em] uppercase text-muted-foreground bg-paper-2',
                  'px-[var(--s-3,12px)] py-[var(--s-2,8px)] border-b border-line-soft',
                  stickyHeader && 'sticky top-0 z-[1]',
                  sortable && col.sortable && 'cursor-pointer select-none',
                )}
                onClick={sortable && col.sortable ? () => handleSort(col.key) : undefined}
              >
                <span className="inline-flex items-center gap-1">
                  {col.label}
                  {sortable && col.sortable && sortKey === col.key && (
                    sortDir === 'asc' ? <ChevronUp size={12} /> : <ChevronDown size={12} />
                  )}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row, i) => (
            <tr
              key={i}
              className={cn(
                'transition-colors border-b border-line-soft last:border-b-0',
                onRowClick ? 'cursor-pointer hover:bg-accent-soft' : 'hover:bg-bg/50',
              )}
              style={{ transition: 'var(--t-fast)' }}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
            >
              {columns.map((col) => (
                <td key={col.key} className="px-[var(--s-3,12px)] py-[var(--s-2,8px)] align-top">
                  {col.render ? col.render(row) : ((row as Record<string, unknown>)[col.key] as ReactNode)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      )}
      {pagination && <DataTablePager {...pagination} />}
    </div>
  );
}

/**
 * Footer pager for server-side pagination. Prev disabled on page 1; Next disabled
 * on the last page (derived from `total`/`pageSize`). Fires `onPageChange` with the
 * requested 1-based page — the parent owns the page state (+ react-query key).
 */
export function DataTablePager({
  page,
  pageSize,
  total,
  onPageChange,
  isFetching,
}: DataTablePaginationProps) {
  const intl = useIntl();
  const lastPage = Math.max(1, Math.ceil(total / pageSize));
  const isFirst = page <= 1;
  const isLast = page >= lastPage;

  const [inputVal, setInputVal] = useState(String(page));
  useEffect(() => setInputVal(String(page)), [page]);

  const commit = () => {
    const n = parseInt(inputVal, 10);
    if (!isNaN(n) && n >= 1 && n <= lastPage) {
      onPageChange(n);
    } else {
      setInputVal(String(page));
    }
  };

  return (
    <div className={cn('flex items-center justify-center gap-3 pt-3', isFetching && 'opacity-60')}>
      <Pagination className="mx-0 w-auto">
        <PaginationContent className="gap-1">
          <PaginationItem>
            <PaginationPrevious
              data-testid="datatable-prev"
              label={intl.formatMessage({ id: 'pagination.prev' })}
              disabled={isFirst}
              aria-disabled={isFirst}
              onClick={() => { if (!isFirst) onPageChange(page - 1); }}
              className={cn(isFirst && 'pointer-events-none opacity-50')}
            />
          </PaginationItem>
          <PaginationItem className="flex items-center gap-1.5 px-1">
            <input
              data-testid="datatable-page-of"
              type="number"
              min={1}
              max={lastPage}
              value={inputVal}
              onChange={(e) => setInputVal(e.target.value)}
              onBlur={commit}
              onKeyDown={(e) => { if (e.key === 'Enter') { e.currentTarget.blur(); commit(); } }}
              className="w-10 rounded border border-input bg-background text-center text-[12px] leading-none py-1 focus:outline-none focus:ring-1 focus:ring-ring [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
              aria-label={intl.formatMessage({ id: 'pagination.page' })}
            />
            <span className="text-[12px] text-muted-foreground select-none">
              / {lastPage}
              <span className="ml-1.5 text-muted-foreground/60">({total})</span>
            </span>
          </PaginationItem>
          <PaginationItem>
            <PaginationNext
              data-testid="datatable-next"
              label={intl.formatMessage({ id: 'pagination.next' })}
              disabled={isLast}
              aria-disabled={isLast}
              onClick={() => { if (!isLast) onPageChange(page + 1); }}
              className={cn(isLast && 'pointer-events-none opacity-50')}
            />
          </PaginationItem>
        </PaginationContent>
      </Pagination>
    </div>
  );
}

export default DataTable;
