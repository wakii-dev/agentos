/**
 * Stage 5 — Domain components responsive remediation snapshot tests.
 *
 * Locks in the responsive Tailwind classes added in Stage 5 of the
 * Design System Apply (D1.5.6). If any of these `sm:` / `lg:` /
 * `flex-col` modifiers regress, this suite fails with a precise diff.
 *
 * Risk #7 mitigation — these tests validate the *additive* nature of the
 * Stage 5 changes (no semantic behavior touched, just responsive
 * variants). Existing per-component test suites continue to validate
 * the unchanged behavior.
 */
import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import viMessages from '@/i18n/vi.json';
import { AgentWorkDAG } from '@/components/RunDetail/AgentWorkDAG';
import { RunHeaderCard } from '@/components/RunDetail/RunHeaderCard';
import { FilterRulesTable } from '@/components/builder/FilterRulesTable';
import { RetryPolicyFields } from '@/components/agents/RetryPolicyFields';
import * as tenantModule from '@/lib/tenant';
import type { AgentWorkResponse } from '@/types/agent-work';

const dagFixture: AgentWorkResponse = {
  run_id: 'run_test',
  workflow: { id: 'wf', display_name: 'Test', version: '1.0' },
  status: 'running',
  started_at: null,
  finished_at: null,
  phases: [{ id: 'p1', label_vi: 'P1', agent_ids: ['a1'] }],
  nodes: [
    { task_id: 't1', agent_id: 'a1', display_name: 'Agent 1', kind: 'data_transform', capability: 'x', capability_label_vi: 'X', status: 'running' },
  ],
  edges: [],
  trust_signals: null,
};

function withProviders(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
          {ui}
        </IntlProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe('Stage 5 — RunDetail/AgentWorkDAG responsive', () => {
  it('uses single-column grid on mobile, [220px_1fr] on lg+', () => {
    const { container } = render(withProviders(<AgentWorkDAG data={dagFixture} onSelectAgent={() => {}} />));
    const wrapper = container.querySelector('[data-testid="agent-work-dag"]');
    expect(wrapper).not.toBeNull();
    const cls = wrapper?.className ?? '';
    expect(cls).toMatch(/grid-cols-1/);
    expect(cls).toMatch(/lg:grid-cols-\[220px_1fr\]/);
  });

  it('phase aside has bounded mobile height + uncapped on lg+', () => {
    const { container } = render(withProviders(<AgentWorkDAG data={dagFixture} onSelectAgent={() => {}} />));
    const aside = container.querySelector('aside');
    expect(aside).not.toBeNull();
    const cls = aside?.className ?? '';
    expect(cls).toMatch(/max-h-\[160px\]/);
    expect(cls).toMatch(/lg:max-h-none/);
  });
});

describe('Stage 5 — RunDetail/RunHeaderCard responsive', () => {
  const baseData: { status: string; workflow: { id: string; display_name: string }; started_at: string | null; finished_at: string | null } = {
    status: 'running',
    workflow: { id: 'wf', display_name: 'Workflow Test' },
    started_at: null,
    finished_at: null,
  };

  it('header layout stacks on mobile and rows on sm+', () => {
    const { container } = render(
      withProviders(
        <RunHeaderCard
          data={baseData as never}
          runId="run_x"
          canRerun
          canCancel
          onRerunWhole={() => {}}
          onCancel={() => {}}
        />,
      ),
    );
    // Find the outer flex container that has the responsive col→row classes.
    const flexes = Array.from(container.querySelectorAll('div.flex'));
    const layout = flexes.find((el) => /flex-col/.test(el.className) && /sm:flex-row/.test(el.className));
    expect(layout).toBeTruthy();
  });

  it('action button row wraps on mobile (sm:flex-nowrap on sm+)', () => {
    const { container } = render(
      withProviders(
        <RunHeaderCard
          data={baseData as never}
          runId="run_x"
          canRerun
          canCancel
          onRerunWhole={() => {}}
          onCancel={() => {}}
        />,
      ),
    );
    // Find a button container that has flex-wrap + sm:flex-nowrap
    const actionRows = Array.from(container.querySelectorAll('div.flex'));
    const wrappable = actionRows.find((el) => /flex-wrap/.test(el.className) && /sm:flex-nowrap/.test(el.className));
    expect(wrappable).toBeTruthy();
  });
});

describe('Stage 5 — builder/FilterRulesTable responsive', () => {
  it('table is wrapped in overflow-x-auto + has min-w guard', () => {
    const { container } = render(
      withProviders(<FilterRulesTable rules={[{ column: 'c', match: 'equals', values: ['v'], action: 'exclude' }]} onChange={() => {}} />),
    );
    const scrollWrap = container.querySelector('div.overflow-x-auto');
    expect(scrollWrap).not.toBeNull();
    const table = container.querySelector('table');
    expect(table?.className).toMatch(/min-w-\[480px\]/);
  });
});

describe('Stage 5 — agents/RetryPolicyFields responsive', () => {
  it('grid is 1 col on mobile, 2 col on sm+', () => {
    const { container } = render(
      withProviders(<RetryPolicyFields value={{ max_attempts: 3 }} onChange={() => {}} />),
    );
    const grid = container.querySelector('div.grid');
    expect(grid).not.toBeNull();
    const cls = grid?.className ?? '';
    expect(cls).toMatch(/grid-cols-1/);
    expect(cls).toMatch(/sm:grid-cols-2/);
  });
});

describe('Tenant brand — DB-driven (tenant-management-db-sot R-4)', () => {
  // The hardcoded `TENANT_META` static map + `'frt'|'fptshop'|'longchau'` union
  // were removed: tenant list + brand metadata now come from `GET /tenants`. This
  // test locks in that the de-hardcode contract holds (no static map re-introduced).
  it('does NOT export a static TENANT_META map', () => {
    expect('TENANT_META' in tenantModule).toBe(false);
  });

  it('exports TenantProvider + useTenant (the DB-driven context)', () => {
    expect(typeof tenantModule.TenantProvider).toBe('function');
    expect(typeof tenantModule.useTenant).toBe('function');
  });
});
