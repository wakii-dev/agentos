import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AgentConfigPanel } from '@/components/builder/AgentConfigPanel';

const mockSchema = {
  properties: {
    source_field: { type: 'string', description: 'Field to transform' },
    output_format: { type: 'string', enum: ['json', 'csv', 'xlsx'] },
    max_retries: { type: 'integer', minimum: 0, maximum: 10 },
    enabled: { type: 'boolean' },
    tags: { type: 'array', items: { type: 'string' } },
    webhook_url: { type: 'string', format: 'uri' },
  },
  required: ['source_field'],
};

vi.mock('@/lib/api', () => ({
  api: {
    getAgentTypeConfigSchema: vi.fn(() => Promise.resolve(mockSchema)),
  },
}));

function renderPanel(config: Record<string, unknown> = {}, onChange = vi.fn()) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return {
    onChange,
    ...render(
      <QueryClientProvider client={qc}>
        <IntlProvider locale="en" messages={{}}>
          <AgentConfigPanel stepType="transform" config={config} onChange={onChange} />
        </IntlProvider>
      </QueryClientProvider>,
    ),
  };
}

describe('AgentConfigPanel', () => {
  it('renders string field as text input', async () => {
    renderPanel({ source_field: 'amount' });
    await waitFor(() => expect(screen.getByDisplayValue('amount')).toBeInTheDocument());
  });

  it('renders enum field as select', async () => {
    renderPanel({ output_format: 'json' });
    await waitFor(() => {
      const select = screen.getByDisplayValue('json');
      expect(select.tagName).toBe('SELECT');
    });
  });

  it('renders integer field as number input', async () => {
    renderPanel({ max_retries: 3 });
    await waitFor(() => {
      const input = screen.getByDisplayValue('3');
      expect(input).toHaveAttribute('type', 'number');
    });
  });

  it('renders boolean field as checkbox', async () => {
    renderPanel({ enabled: true });
    await waitFor(() => {
      const cb = screen.getByRole('checkbox');
      expect(cb).toBeChecked();
    });
  });

  it('fires onChange when string field changes', async () => {
    const onChange = vi.fn();
    renderPanel({ source_field: '' }, onChange);
    await waitFor(() => screen.getByTestId('agent-config-panel'));
    const input = screen.getByLabelText(/Source Field/i);
    fireEvent.change(input, { target: { value: 'new_val' } });
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ source_field: 'new_val' }));
  });

  it('renders array field as comma-separated input', async () => {
    renderPanel({ tags: ['a', 'b'] });
    await waitFor(() => expect(screen.getByDisplayValue('a, b')).toBeInTheDocument());
  });

  it('renders uri field with url type', async () => {
    renderPanel({ webhook_url: 'https://example.com' });
    await waitFor(() => {
      const input = screen.getByDisplayValue('https://example.com');
      expect(input).toHaveAttribute('type', 'url');
    });
  });
});
