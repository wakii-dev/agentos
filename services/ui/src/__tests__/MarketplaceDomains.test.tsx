import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, renderHook } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: { listDomains: vi.fn() },
}));

import { api } from '@/lib/api';
import Marketplace from '@/pages-next/marketplace/Marketplace';
import { useDomains } from '@/hooks/useDomains';
import type { DomainMeta } from '@/types/api';

const DOMAINS: DomainMeta[] = [
  { slug: 'finance', name: 'Finance', vertical: 'finance', owner_role: 'r', default_approver_role: 'r', status: 'active', template_ids: [], keywords: [] },
  { slug: 'hr', name: 'HR', vertical: 'hr', owner_role: 'r', default_approver_role: 'r', status: 'active', template_ids: [], keywords: [] },
  // a vertical with no curated i18n label → humanized from slug
  { slug: 'tax_recon', name: 'Tax Recon', vertical: 'tax_recon', owner_role: 'r', default_approver_role: 'r', status: 'active', template_ids: [], keywords: [] },
];

function makeWrapper() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        {children}
      </IntlProvider>
    </QueryClientProvider>
  );
}

describe('useDomains', () => {
  beforeEach(() => vi.clearAllMocks());

  it('derives a de-duplicated, sorted vertical list from listDomains', async () => {
    (api.listDomains as ReturnType<typeof vi.fn>).mockResolvedValue(DOMAINS);
    const { result } = renderHook(() => useDomains(), { wrapper: makeWrapper() });
    await waitFor(() => expect(result.current.domains.length).toBe(3));
    expect(result.current.verticals).toEqual(['finance', 'hr', 'tax_recon']);
  });
});

describe('Marketplace vertical filter (DB-backed)', () => {
  beforeEach(() => vi.clearAllMocks());

  it('renders the vertical options from the mocked listDomains', async () => {
    (api.listDomains as ReturnType<typeof vi.fn>).mockResolvedValue(DOMAINS);
    const user = userEvent.setup();
    render(<Marketplace />, { wrapper: makeWrapper() });

    // open the vertical Select
    await waitFor(() => expect(screen.getByLabelText('Vertical')).toBeInTheDocument());
    await user.click(screen.getByLabelText('Vertical'));

    // 'all' is always offered, plus the catalog verticals (curated + humanized labels)
    await waitFor(() => expect(screen.getByRole('option', { name: 'All verticals' })).toBeInTheDocument());
    expect(screen.getByText('Finance')).toBeInTheDocument();
    expect(screen.getByText('HR')).toBeInTheDocument();
    // humanized fallback for a vertical with no curated i18n label
    expect(screen.getByText('Tax Recon')).toBeInTheDocument();
  });
});
