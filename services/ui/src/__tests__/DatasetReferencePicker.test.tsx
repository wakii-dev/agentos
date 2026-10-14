import { describe, expect, it, vi } from 'vitest';
import { useState } from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import en from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: { listDatasetCatalog: vi.fn().mockResolvedValue({ datasets: [
    { dataset_id: 'tenant:hidden:a', portal: 'portal-a', columns_raw: ['invoice_id', 'amount'] },
    { dataset_id: 'tenant:hidden:b', portal: 'portal-b', columns_raw: ['sku'] },
  ] }) },
}));

import { DatasetReferencePicker } from '@/components/builder/DatasetReferencePicker';

function renderPicker(props: Partial<React.ComponentProps<typeof DatasetReferencePicker>> = {}) {
  const onChange = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const initialValue = props.value ?? { mode: 'upstream' as const, from_step: 'persist-1' };
  function ControlledPicker() {
    const [value, setValue] = useState(initialValue);
    return <DatasetReferencePicker {...props} value={value}
      upstreamSteps={[{ id: 'persist-1', label: 'Persist invoices' }]}
      onChange={(next) => { onChange(next); setValue(next); }} />;
  }
  render(
    <QueryClientProvider client={client}>
      <IntlProvider locale="en" messages={en as Record<string, string>}>
        <ControlledPicker />
      </IntlProvider>
    </QueryClientProvider>,
  );
  return onChange;
}

describe('DatasetReferencePicker', () => {
  it('stores an upstream symbolic step reference, never a static dataset id', async () => {
    const onChange = renderPicker();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Earlier dataset step'), 'persist-1');
    expect(onChange).toHaveBeenCalledWith({ mode: 'upstream', from_step: 'persist-1' });
  });

  it('switches to catalog mode and shows tenant-filtered API results without a tenant selector', async () => {
    const onChange = renderPicker();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Dataset source'), 'catalog');
    expect(onChange).toHaveBeenCalledWith({ mode: 'catalog', dataset_id: '' });
    expect(await screen.findByRole('option', { name: /portal-a/ })).toBeInTheDocument();
    expect(screen.queryByLabelText(/tenant/i)).not.toBeInTheDocument();
  });

  it('emits only the catalog discriminator and previews columns', async () => {
    const onChange = renderPicker({ value: { mode: 'catalog', dataset_id: 'tenant:hidden:a' } });
    const user = userEvent.setup();
    await waitFor(() => expect(screen.getByLabelText('Dataset')).toBeInTheDocument());
    expect(screen.getByTestId('dataset-columns')).toHaveTextContent('invoice_id, amount');
    await user.selectOptions(screen.getByLabelText('Dataset'), 'tenant:hidden:b');
    expect(onChange).toHaveBeenCalledWith({ mode: 'catalog', dataset_id: 'tenant:hidden:b' });
  });
});
