import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { CopilotPanel } from '@/components/builder/CopilotPanel';

const mockAiDraftWorkflow = vi.fn();

vi.mock('@/lib/api', () => ({
  api: {
    aiDraftWorkflow: (...args: unknown[]) => mockAiDraftWorkflow(...args),
  },
}));

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

function renderPanel(props: Partial<Parameters<typeof CopilotPanel>[0]> = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const setNodes = vi.fn();
  const setEdges = vi.fn();
  return {
    setNodes,
    setEdges,
    ...render(
      <QueryClientProvider client={qc}>
        <IntlProvider locale="en" messages={{}}>
          <CopilotPanel
            templateId="tpl-1"
            setNodes={setNodes}
            setEdges={setEdges}
            canEdit={true}
            {...props}
          />
        </IntlProvider>
      </QueryClientProvider>,
    ),
  };
}

describe('CopilotPanel', () => {
  it('renders title, textarea, and button when canEdit=true', () => {
    renderPanel();
    expect(screen.getByTestId('copilot-panel')).toBeInTheDocument();
    expect(screen.getByRole('textbox')).toBeInTheDocument();
    expect(screen.getByRole('button')).toBeInTheDocument();
  });

  it('returns null when canEdit=false', () => {
    const { container } = renderPanel({ canEdit: false });
    expect(container.innerHTML).toBe('');
  });

  it('button is disabled when textarea is empty', () => {
    renderPanel();
    expect(screen.getByRole('button')).toBeDisabled();
  });

  it('calls api and applies nodes on success', async () => {
    mockAiDraftWorkflow.mockResolvedValueOnce({
      graph_dsl: {
        nodes: [{ id: 'n1', data: { label: 'Step 1' }, position: { x: 0, y: 0 } }],
        edges: [{ id: 'e1', source: 'n1', target: 'n2' }],
        template_id: 'tpl-1',
      },
      runtime_dsl: { steps: [] },
      validation: { valid: true, errors: [], details: [] },
      explanation: 'Generated OK',
      audit_id: 'aud-1',
    });

    const { setNodes, setEdges } = renderPanel();
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'test workflow' } });
    fireEvent.click(screen.getByRole('button'));

    await waitFor(() => {
      expect(setNodes).toHaveBeenCalled();
      expect(setEdges).toHaveBeenCalled();
    });

    // Verify _ai_generated flag
    const updater = setNodes.mock.calls[0][0];
    const result = updater([]);
    expect(result[0].data._ai_generated).toBe(true);
  });

  it('shows error toast on 503', async () => {
    mockAiDraftWorkflow.mockRejectedValueOnce(new Error('503 Service Unavailable'));
    const { toast } = await import('sonner');

    renderPanel();
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'test' } });
    fireEvent.click(screen.getByRole('button'));

    await waitFor(() => {
      expect(toast.error).toHaveBeenCalled();
    });
  });
});
