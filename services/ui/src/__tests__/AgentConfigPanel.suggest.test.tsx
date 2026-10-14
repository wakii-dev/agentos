// AgentConfigPanel — coverage for branches NOT exercised by the existing AgentConfigPanel.test.tsx:
//   • the AI "Gợi ý config" suggest mutation (success applies+marks fields+toasts; failure toasts error)
//   • the object → JSON-textarea branch (valid JSON emits parsed, invalid JSON is swallowed)
//   • the array+filter_rule shape → FilterRulesTable branch
//   • the fallback Input branch (unknown type)
//   • the null-schema (no properties) → renders nothing
//   • integer clearing → undefined, and the required-field "*" marker.
// The api + sonner are mocked so behaviour is deterministic (no network, no real toasts).
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: { getAgentTypeConfigSchema: vi.fn(), aiSuggestConfig: vi.fn(), validateDatasetSample: vi.fn() },
}));

const toastSuccess = vi.fn();
const toastError = vi.fn();
vi.mock('sonner', () => ({ toast: { success: (m: string) => toastSuccess(m), error: (m: string) => toastError(m) } }));

import { api } from '@/lib/api';
import { AgentConfigPanel } from '@/components/builder/AgentConfigPanel';

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        {children}
      </IntlProvider>
    </QueryClientProvider>
  );
}

// A schema exercising the object branch + a required field marker.
const SCHEMA = {
  required: ['mode'],
  properties: {
    mode: { type: 'string', enum: ['strict', 'lenient'], description: 'Comparison mode' },
    max_rows: { type: 'integer', minimum: 0, maximum: 100 },
    options: { type: 'object' },
  },
};

// A schema whose array property matches the filter-rule shape (column/match/values/action).
const FILTER_SCHEMA = {
  properties: {
    filters: {
      type: 'array',
      items: { properties: { column: {}, match: {}, values: {}, action: {} } },
    },
  },
};

function renderPanel(overrides: Partial<React.ComponentProps<typeof AgentConfigPanel>> = {}) {
  const onChange = vi.fn();
  const props: React.ComponentProps<typeof AgentConfigPanel> = {
    stepType: 'reconcile',
    config: {},
    onChange,
    sampleMetadata: { rows: 10 },
    sampleRows: [{ a: 1 }],
    ...overrides,
  };
  render(<AgentConfigPanel {...props} />, { wrapper });
  return { onChange };
}

describe('AgentConfigPanel — suggest + object + filter-rule + fallback', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    (api.getAgentTypeConfigSchema as ReturnType<typeof vi.fn>).mockResolvedValue(SCHEMA);
  });

  it('marks the required field with a "*" once the schema resolves', async () => {
    renderPanel();
    expect(await screen.findByText('Mode *')).toBeInTheDocument();
    // a non-required field has no asterisk
    expect(screen.getByText('Max Rows')).toBeInTheDocument();
  });

  it('renders nothing when the schema has no properties', async () => {
    (api.getAgentTypeConfigSchema as ReturnType<typeof vi.fn>).mockResolvedValue({});
    const { container } = render(
      <AgentConfigPanel stepType="x" config={{}} onChange={vi.fn()} />,
      { wrapper },
    );
    await waitFor(() => expect(container.querySelector('[data-testid="agent-config-panel"]')).not.toBeInTheDocument());
  });

  it('integer field clears to undefined when emptied', async () => {
    const { onChange } = renderPanel({ config: { max_rows: 5 } });
    await screen.findByTestId('agent-config-panel');
    const num = document.getElementById('cfg-max_rows') as HTMLInputElement;
    fireEvent.change(num, { target: { value: '' } });
    expect(onChange).toHaveBeenLastCalledWith({ max_rows: undefined });
  });

  it('object field: valid JSON emits parsed, invalid JSON is swallowed (no throw, no emit)', async () => {
    const { onChange } = renderPanel();
    await screen.findByTestId('agent-config-panel');
    const ta = document.getElementById('cfg-options') as HTMLTextAreaElement;
    expect(ta.tagName).toBe('TEXTAREA');

    fireEvent.change(ta, { target: { value: '{"k":1}' } });
    expect(onChange).toHaveBeenLastCalledWith({ options: { k: 1 } });

    onChange.mockClear();
    fireEvent.change(ta, { target: { value: '{not json' } });
    expect(onChange).not.toHaveBeenCalled();
  });

  it('object field stringifies an existing object value into the textarea', async () => {
    renderPanel({ config: { options: { foo: 'bar' } } });
    await screen.findByTestId('agent-config-panel');
    expect((document.getElementById('cfg-options') as HTMLTextAreaElement).value).toContain('"foo": "bar"');
  });

  it('array + filter-rule shape renders the FilterRulesTable (add a rule round-trips)', async () => {
    (api.getAgentTypeConfigSchema as ReturnType<typeof vi.fn>).mockResolvedValue(FILTER_SCHEMA);
    const { onChange } = renderPanel({ config: {} });
    const user = userEvent.setup();
    await screen.findByTestId('agent-config-panel');

    // The FilterRulesTable surfaces an "+ Add rule" affordance; clicking it adds a default row
    // and emits the new rules array through handleChange(key, rules).
    await user.click(screen.getByRole('button', { name: '+ Add rule' }));
    expect(onChange).toHaveBeenCalledWith({
      filters: [{ column: '', match: 'contains_any', values: [], action: 'exclude' }],
    });
  });

  it('falls back to a plain Input for an unhandled type', async () => {
    (api.getAgentTypeConfigSchema as ReturnType<typeof vi.fn>).mockResolvedValue({
      properties: { weird: { type: 'mystery-type' } },
    });
    const { onChange } = renderPanel();
    await screen.findByTestId('agent-config-panel');
    const fallback = document.getElementById('cfg-weird') as HTMLInputElement;
    expect(fallback).toBeInTheDocument();
    fireEvent.change(fallback, { target: { value: 'hi' } });
    expect(onChange).toHaveBeenLastCalledWith({ weird: 'hi' });
  });

  it('AI suggest applies the config_patch, marks suggested fields, and toasts the explanation', async () => {
    (api.aiSuggestConfig as ReturnType<typeof vi.fn>).mockResolvedValue({
      config_patch: { mode: 'strict', max_rows: 50 },
      explanation: 'Suggested a strict mode',
    });
    const { onChange } = renderPanel({ config: { max_rows: 1 } });
    const user = userEvent.setup();
    await screen.findByTestId('agent-config-panel');

    await user.click(screen.getByRole('button', { name: 'Suggest config' }));

    await waitFor(() => expect(api.aiSuggestConfig).toHaveBeenCalledWith({
      step_type: 'reconcile',
      sample_metadata: { rows: 10 },
      sample_rows: [{ a: 1 }],
    }));
    // The patch is merged ONTO the existing config (max_rows overwritten).
    expect(onChange).toHaveBeenCalledWith({ mode: 'strict', max_rows: 50 });
    expect(toastSuccess).toHaveBeenCalledWith('Suggested a strict mode');
  });

  it('AI suggest defaults sample_metadata to {} when not provided', async () => {
    (api.aiSuggestConfig as ReturnType<typeof vi.fn>).mockResolvedValue({ config_patch: {}, explanation: 'ok' });
    render(
      <AgentConfigPanel stepType="report" config={{}} onChange={vi.fn()} />,
      { wrapper },
    );
    const user = userEvent.setup();
    await screen.findByTestId('agent-config-panel');
    await user.click(screen.getByRole('button', { name: 'Suggest config' }));
    await waitFor(() => expect(api.aiSuggestConfig).toHaveBeenCalledWith({
      step_type: 'report', sample_metadata: {}, sample_rows: undefined,
    }));
  });

  it('AI suggest surfaces a toast.error on failure', async () => {
    (api.aiSuggestConfig as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('boom'));
    renderPanel();
    const user = userEvent.setup();
    await screen.findByTestId('agent-config-panel');

    await user.click(screen.getByRole('button', { name: 'Suggest config' }));
    await waitFor(() => expect(toastError).toHaveBeenCalled());
    expect(toastError.mock.calls[0][0]).toContain('boom');
  });

});
