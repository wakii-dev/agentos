import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    getAgentTypeConfigSchema: vi.fn().mockResolvedValue({
      required: ['natural_key'],
      properties: { natural_key: { type: 'array', items: { type: 'string' } } },
    }),
    aiSuggestConfig: vi.fn(),
    validateDatasetSample: vi.fn(),
    teamActivityConfig: vi.fn().mockResolvedValue({}),
  },
}));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { api } from '@/lib/api';
import { ActivityConfigEditor } from '@/pages-next/teamCreation/ActivityConfigEditor';
import { DATE_FORMATS } from '@/components/builder/DatasetActivityConfig';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <QueryClientProvider client={new QueryClient()}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        {children}
      </IntlProvider>
    </QueryClientProvider>
  );
}

describe('ActivityConfigEditor', () => {
  it('offers common date-only and date-time formats', () => {
    const values = DATE_FORMATS.map(({ value }) => value);
    const labels = DATE_FORMATS.map(({ label }) => label);
    expect(new Set(values).size).toBe(values.length);
    expect(new Set(labels).size).toBe(labels.length);
    expect(values).toContain('yyyy-MM-dd HH:mm:ss');
    expect(values).toContain('dd/MM/yyyy HH:mm:ss');
    expect(values).toContain('yyyy-MM-ddTHH:mm:ss');
    expect(values).toContain('yyyyMMdd');
  });

  it('edits and persists an activity config without requiring an agent spec', async () => {
    const user = userEvent.setup();
    render(
      <ActivityConfigEditor
        sessionId="ts_1" agentId="dataset_sink_0" archetype="dataset_sink"
        config={{ portal: 'FRT' }}
        columns={['request_id']}
      />,
      { wrapper },
    );
    await user.click(screen.getByText('Cấu hình'));
    await user.click(screen.getByTestId('dataset-natural-key').getElementsByTagName('button')[0]);
    await user.click(screen.getByRole('menuitemcheckbox', { name: 'request_id' }));
    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.teamActivityConfig).toHaveBeenCalledWith(
      'ts_1', 'dataset_sink_0', { portal: 'FRT', natural_key: ['request_id'] },
    ));
  });
});
