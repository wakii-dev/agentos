import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({ api: {
  getAgentTypeConfigSchema: vi.fn((type: string) => Promise.resolve(type === 'dataset_sink' ? {
    required: ['natural_key'], properties: {
      natural_key: { type: 'array', items: { type: 'string' } },
      business_date_field: { type: ['string', 'null'] },
    },
  } : {
    required: ['dataset_ref', 'period'], properties: {
      dataset_ref: { type: 'object' }, period: { type: 'string', enum: ['today', 'wtd'] },
    },
  })),
  aiSuggestConfig: vi.fn(),
  getDatasetCatalog: vi.fn().mockResolvedValue([]),
} }));

import { IntakeRetentionEditor } from '@/pages-next/teamCreation/IntakeRetentionEditor';

function wrapper({ children }: { children: React.ReactNode }) {
  return <QueryClientProvider client={new QueryClient()}>
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>{children}</IntlProvider>
  </QueryClientProvider>;
}

function ControlledEditor({ initial, columns, onChange }: {
  initial: Record<string, unknown>; columns: string[]; onChange: ReturnType<typeof vi.fn>;
}) {
  const [retention, setRetention] = useState(initial);
  return <IntakeRetentionEditor retentions={[retention]} columns={columns} startIndex={0}
    onChange={(_, patch) => {
      setRetention((current) => ({ ...current, ...patch }));
      onChange(0, patch);
    }} />;
}

describe('IntakeRetentionEditor', () => {
  it('reuses sampled source columns and renders separate activity forms', async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<ControlledEditor initial={{ mode: 'write_then_read', period: 'wtd' }}
      columns={['request_id', 'created_date']} onChange={onChange} />, { wrapper });

    expect(screen.getByTestId('retention-write-0')).toHaveTextContent('1. Save data for later runs');
    expect(screen.getByTestId('retention-read-0')).toHaveTextContent('2. Use saved data for cumulative calculations');
    expect(screen.getByTestId('retention-read-0')).toHaveTextContent('Data saved in the previous step');
    await user.click(screen.getByTestId('dataset-natural-key').getElementsByTagName('button')[0]);
    await user.click(screen.getByRole('menuitemcheckbox', { name: 'request_id' }));
    await user.click(screen.getByRole('menuitemcheckbox', { name: 'created_date' }));
    expect(onChange).toHaveBeenCalledWith(0, expect.objectContaining({ natural_key: ['request_id'] }));
    expect(screen.getByTestId('dataset-natural-key')).toHaveTextContent('2 columns selected: request_id, created_date');
    expect(screen.queryByText('Tải tệp mẫu cho dataset')).not.toBeInTheDocument();
  });

  it('collects the date source, duplicate handling and personal-data columns in plain language', async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<ControlledEditor initial={{ mode: 'write' }}
      columns={['request_id', 'created_date', 'customer_phone']} onChange={onChange} />, { wrapper });

    await user.click(screen.getByRole('radio', { name: 'Yes' }));
    expect(screen.getByLabelText(/Date column used for cumulative calculations/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Date data format/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Date data format/)).toHaveTextContent('DD/MM/YYYY HH:mm:ss');
    await user.selectOptions(screen.getByLabelText(/Date column used for cumulative calculations/), 'created_date');
    await user.selectOptions(screen.getByLabelText(/When matching records appear/), 'keep_last');
    await user.click(screen.getByTestId('dataset-pii-columns').getElementsByTagName('button')[0]);
    await user.click(screen.getByRole('menuitemcheckbox', { name: 'customer_phone' }));

    expect(onChange).toHaveBeenCalledWith(0, expect.objectContaining({ business_date_mode: 'field' }));
    expect(onChange).toHaveBeenCalledWith(0, expect.objectContaining({ business_date_field: 'created_date' }));
    expect(onChange).toHaveBeenCalledWith(0, expect.objectContaining({ dedupe_in_batch: 'keep_last' }));
    expect(onChange).toHaveBeenCalledWith(0, expect.objectContaining({ pii_policy: { columns: ['customer_phone'] } }));
  });

  it('uses the fetch receipt date when the sample has no date column', async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<ControlledEditor initial={{ mode: 'write' }} columns={['request_id']} onChange={onChange} />, { wrapper });
    await user.click(screen.getByRole('radio', { name: 'No' }));
    expect(screen.getByTestId('dataset-batch-date-help')).toHaveTextContent('fetched date in the receipt');
    expect(onChange).toHaveBeenCalledWith(0, expect.objectContaining({ business_date_param: 'as_of_date' }));
  });

  it('requires an explicit portal date mode and persists either choice', async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<ControlledEditor initial={{ mode: 'write' }} columns={['request_id']} onChange={onChange} />, { wrapper });

    expect(screen.getByTestId('dataset-coverage-mode').querySelector('input:checked')).toBeNull();
    await user.click(screen.getByRole('radio', { name: /operator selects From date/ }));
    expect(onChange).toHaveBeenCalledWith(0, { coverage_mode: 'run_input_range' });
    await user.click(screen.getByRole('radio', { name: /portal exports the previous day/ }));
    expect(onChange).toHaveBeenCalledWith(0, { coverage_mode: 'previous_day' });
  });

  it('emits field-level patches so later edits cannot overwrite earlier retention choices', async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<ControlledEditor initial={{ mode: 'write_then_read', period: 'wtd' }}
      columns={['Id', 'Ngày tạo phiếu']} onChange={onChange} />, { wrapper });

    await user.click(screen.getByRole('radio', { name: 'Yes' }));
    await user.selectOptions(screen.getByLabelText(/Date column used for cumulative calculations/), 'Ngày tạo phiếu');
    await user.selectOptions(screen.getByLabelText(/Date data format/), 'yyyy-MM-dd HH:mm:ss');

    expect(onChange).toHaveBeenNthCalledWith(2, 0, { business_date_field: 'Ngày tạo phiếu' });
    expect(onChange).toHaveBeenNthCalledWith(3, 0, { date_format: 'yyyy-MM-dd HH:mm:ss' });
  });
});
