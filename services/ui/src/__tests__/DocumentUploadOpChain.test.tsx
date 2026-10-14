import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, renderHook, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    postIntakeConfirm: vi.fn(), intakeSampleColumns: vi.fn(), intakeDryRun: vi.fn(), intakeInferJoin: vi.fn(),
    getArchetypes: vi.fn(), deleteSampleFile: vi.fn(), getIntake: vi.fn(), upload: vi.fn(),
    putIntakeTestInput: vi.fn(),
    teamTrial: vi.fn(),
  },
}));

import { api } from '@/lib/api';
import { OpChainEditor } from '@/pages-next/teamCreation/OpChainEditor';
import { firstConsumerSourceContracts, resolveIntakeSourceContracts } from '@/pages-next/teamCreation/IntakeOpChainContainerDerivations';
import { useIntakeOpOpeners } from '@/pages-next/teamCreation/useIntakeOpOpeners';
import type { IntakeTransform, SourceSample } from '@/lib/api';

function wrapper({ children }: { children: React.ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  </QueryClientProvider>;
}

describe('document upload op chain', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.postIntakeConfirm).mockResolvedValue({ built: false, issues: [] });
    vi.mocked(api.getIntake).mockResolvedValue({ intake: null, sample_columns: {} });
    vi.mocked(api.deleteSampleFile).mockResolvedValue({ ok: true, slot: null });
    vi.mocked(api.upload).mockResolvedValue({
      id: 'up-document', filename: 'sample.pdf', path: '/tmp/sample.pdf',
      source_samples: { 'Tài liệu người dùng': { kind: 'upload', content_kind: 'document', revision: 1,
        files: [{ sample_id: 'doc-1', filename: 'sample.pdf', sha256: 'hash', size_bytes: 9 }] } },
    });
    vi.mocked(api.getArchetypes).mockResolvedValue([]);
    vi.mocked(api.putIntakeTestInput).mockResolvedValue({
      input_name: 'trang_luat_url', value: 'https://example.test/law', format: 'uri',
    });
    vi.mocked(api.teamTrial).mockResolvedValue({
      results: [], overall_status: 'pass', real_pass: true, not_ready: false,
    });
    vi.mocked(api.intakeDryRun).mockResolvedValue({
      ok: true, issues: [], preview: {
        per_op: [], final: { columns: [], rows: 0, sample_rows: [] }, truncated: false,
      },
    });
  });

  it('document input uploads through /uploads without tabular sample-column detection', async () => {
    const user = userEvent.setup();
    const onSourceSamplesChange = vi.fn();
    const transforms: IntakeTransform[] = [{ op: 'normalize', params: {}, description: 'Đọc tài liệu' }];
    render(<OpChainEditor sessionId="s1" transforms={transforms} intake={{
      sources: [{ name: 'Tài liệu người dùng', role: 'input', kind: 'file', content_kind: 'document' }],
      transforms,
    }} sampleColumns={{}} onSourceSamplesChange={onSourceSamplesChange} />, { wrapper });
    const input = screen.getByTestId('sample-uploader-input-Tài liệu người dùng') as HTMLInputElement;
    expect(input.accept).toContain('.pdf');
    expect(input.accept).not.toContain('.csv');
    const document = new File(['%PDF test'], 'sample.pdf', { type: 'application/pdf' });
    await user.upload(input, document);
    await waitFor(() => expect(api.upload).toHaveBeenCalledWith(document, {
      sessionId: 's1', inputName: 'Tài liệu người dùng', contentKind: 'document',
    }));
    expect(api.intakeSampleColumns).not.toHaveBeenCalled();
    expect(onSourceSamplesChange).toHaveBeenCalledWith(expect.objectContaining({
      'Tài liệu người dùng': expect.objectContaining({ kind: 'upload' }),
    }));
  });

  it('keeps the tabular source uploader and removes the second dry-run picker', () => {
    const transforms: IntakeTransform[] = [{ op: 'normalize', params: {}, description: 'Excel' }];
    render(<OpChainEditor sessionId="s-excel" transforms={transforms} intake={{
      sources: [{ name: 'Bảng Excel', role: 'input', kind: 'file', content_kind: 'table' }],
      transforms,
    }} sampleColumns={{}} />, { wrapper });
    expect(screen.getByTestId('sample-uploader-input-Bảng Excel')).toBeInTheDocument();
    expect(screen.queryByTestId('dry-run-file-input')).not.toBeInTheDocument();
    expect(screen.getByTestId('dry-run-run')).toBeDisabled();
    expect(screen.queryByTestId('source-url-control-0')).not.toBeInTheDocument();
  });

  it('keeps sample upload and dry-run available for a configured table source', () => {
    const transforms: IntakeTransform[] = [{
      op: 'filter', from_ref: 'FRT', params: { column: 'Trạng thái', predicate: '= Có' },
    }];
    render(<OpChainEditor sessionId="s-configured" transforms={transforms} intake={{
      sources: [{ name: 'FRT', role: 'input', kind: 'portal', content_kind: 'table' }],
      transforms,
    }} sampleColumns={{}} />, { wrapper });
    expect(screen.getByTestId('sample-uploader-input-FRT')).toBeInTheDocument();
    expect(screen.queryByTestId('dry-run-file-input')).not.toBeInTheDocument();
    expect(screen.queryByTestId('fetch-test-run')).not.toBeInTheDocument();
  });

  it('persists the latest retention config before running the sample', async () => {
    const user = userEvent.setup();
    const retention = {
      mode: 'write_then_read', natural_key: ['Id'], business_date_mode: 'field',
      business_date_field: 'Ngày tạo phiếu', date_format: 'dd/MM/yyyy HH:mm:ss', period: 'wtd',
    };
    const transforms: IntakeTransform[] = [{ op: 'filter', params: { column: 'Id', predicate: '!= null' } }];
    render(<OpChainEditor sessionId="s-sync" transforms={transforms} intake={{
      sources: [{ name: 'FRT', role: 'input', content_kind: 'table' }], transforms,
      retentions: [retention],
    }} sampleColumns={{}} sourceSamples={{ FRT: { kind: 'upload', content_kind: 'table', revision: 1,
      files: [{ sample_id: 'frt-1', filename: 'sample.csv', sha256: 'hash', size_bytes: 12 }] } }} />, { wrapper });
    await user.click(screen.getByTestId('dry-run-run'));
    await waitFor(() => expect(api.intakeDryRun).toHaveBeenCalled());
    expect(api.postIntakeConfirm).toHaveBeenCalledWith('s-sync', expect.objectContaining({
      intake: expect.objectContaining({ retentions: [retention] }),
    }));
    expect(vi.mocked(api.postIntakeConfirm).mock.invocationCallOrder[0])
      .toBeLessThan(vi.mocked(api.intakeDryRun).mock.invocationCallOrder[0]);
  });

  it('shows source readiness without a second picker for a mixed Fetch contract', () => {
    const transforms: IntakeTransform[] = [
      { op: 'normalize', from_ref: 'Web', params: {}, description: 'URL' },
      { op: 'normalize', from_ref: 'Excel', params: {}, description: 'File' },
    ];
    render(<OpChainEditor sessionId="s-mixed" transforms={transforms} intake={{
      sources: [
        { name: 'Web', role: 'input', kind: 'api', content_kind: 'document' },
        { name: 'Excel', role: 'input', kind: 'file', content_kind: 'table' },
      ],
      transforms,
    }} sampleColumns={{}} />, { wrapper });
    expect(screen.getByTestId('fetch-test-source-Web')).toHaveTextContent('No durable sample yet');
    expect(screen.getByTestId('fetch-test-source-Excel')).toHaveTextContent('No durable sample yet');
    expect(screen.queryByTestId('test-run-url-Web')).not.toBeInTheDocument();
    expect(screen.queryByTestId('test-run-file-Excel')).not.toBeInTheDocument();
    expect(screen.getByTestId('fetch-test-run')).toBeDisabled();
  });

  it('requires a configured table stand-in in a mixed source test', () => {
    const transforms: IntakeTransform[] = [
      { op: 'normalize', from_ref: 'Web', params: {} },
      { op: 'filter', from_ref: 'Table', params: { column: 'id', predicate: '!= null' } },
    ];
    render(<OpChainEditor sessionId="s-standin" transforms={transforms} intake={{
      sources: [
        { name: 'Web', role: 'input', kind: 'api', content_kind: 'document' },
        { name: 'Table', role: 'input', kind: 'portal', content_kind: 'table' },
      ], transforms,
    }} sourceSamples={{ Web: { kind: 'url', value: 'https://example.test/doc', format: 'uri' } }} />, { wrapper });
    expect(screen.getByTestId('fetch-test-source-Table')).toHaveTextContent('No durable sample yet');
    expect(screen.getByTestId('fetch-test-run')).toBeDisabled();
  });

  it('URL document input shows a URL field and never offers file upload', async () => {
    const user = userEvent.setup();
    const transforms: IntakeTransform[] = [{ op: 'normalize', params: {}, description: 'Đọc URL' }];
    render(<OpChainEditor sessionId="s-url" transforms={transforms} intake={{
      sources: [{ name: 'Trang luật', role: 'input', kind: 'api', content_kind: 'document' }],
      transforms,
    }} sampleColumns={{}} sourceSamples={{ 'Trang luật': { kind: 'url', content_kind: 'document',
      input_name: 'trang_luat_url', value: 'https://example.test/law', format: 'uri' } }} />, { wrapper });
    expect(screen.queryByTestId('sample-uploader-input-Trang luật')).not.toBeInTheDocument();
    const input = screen.getByRole('textbox', { name: /URL.*Trang luật/i });
    await user.clear(input);
    await user.type(input, 'https://example.test/new-law');
    await user.click(screen.getByRole('button', { name: /Lưu URL|Save URL|Save/i }));
    await waitFor(() => expect(api.putIntakeTestInput).toHaveBeenCalledWith(
      's-url', 'Trang luật', 'https://example.test/new-law', 'source_sample',
    ));
    expect(api.postIntakeConfirm).not.toHaveBeenCalled();
    expect(api.upload).not.toHaveBeenCalled();
    expect(screen.queryByTestId('dry-run-file-input')).not.toBeInTheDocument();
    expect(screen.getByTestId('fetch-test-source-Trang luật')).toHaveTextContent('https://example.test/law');
    expect(screen.queryByTestId('test-run-url-Trang luật')).not.toBeInTheDocument();
    await user.click(screen.getByTestId('fetch-test-run'));
    expect(api.putIntakeTestInput).toHaveBeenCalledTimes(1);
    expect(api.teamTrial).toHaveBeenCalledWith('s-url', 'real');
  });

  it('hydrates a saved URL into the source control after the restore response arrives', async () => {
    const transforms: IntakeTransform[] = [{ op: 'normalize', from_ref: 'Web', params: {} }];
    const intake = { sources: [{ name: 'Web', role: 'input', kind: 'api', content_kind: 'document' }], transforms };
    const view = render(<OpChainEditor sessionId="s-late" transforms={transforms}
      intake={intake} sampleColumns={{}} sourceSamples={{}} />, { wrapper });
    const input = screen.getByRole('textbox', { name: /URL.*Web/i }) as HTMLInputElement;
    expect(input.value).toBe('');
    view.rerender(<OpChainEditor sessionId="s-late" transforms={transforms}
      intake={intake} sampleColumns={{}} sourceSamples={{ Web: { kind: 'url', value: 'https://example.test/doc', format: 'uri' } }} />);
    await waitFor(() => expect(input.value).toBe('https://example.test/doc'));
    expect(screen.getByTestId('fetch-test-run')).toBeEnabled();
  });

  it('makes a single uploaded source ready from the inline manifest and runs without re-upload', async () => {
    const transforms: IntakeTransform[] = [{ op: 'filter', from_ref: 'Bank', params: { column: 'id', predicate: '!= null' } }];
    const manifest: Record<string, SourceSample> = { Bank: { kind: 'upload', content_kind: 'table', revision: 1,
      files: [{ sample_id: 'bank-1', filename: 'bank.csv', sha256: 'hash', size_bytes: 8 }] } };
    vi.mocked(api.intakeSampleColumns).mockResolvedValue({ columns: ['id'],
      slot: { __slot__: 'intake:Bank', columns: ['id'], files: [{ filename: 'bank.csv', columns: ['id'] }] },
      source_samples: manifest,
    });
    function Host() {
      const [samples, setSamples] = useState<Record<string, SourceSample>>({});
      return <OpChainEditor sessionId="s-bank" transforms={transforms} intake={{
        sources: [{ name: 'Bank', role: 'input', kind: 'file', content_kind: 'table' }], transforms,
      }} sampleColumns={{}} sourceSamples={samples}
        onSourceSamplesChange={async (next) => setSamples(next ?? {})} />;
    }
    render(<Host />, { wrapper });
    expect(screen.getByTestId('dry-run-run')).toBeDisabled();
    const sample = new File(['id\n1'], 'bank.csv', { type: 'text/csv' });
    const user = userEvent.setup();
    await user.upload(screen.getByTestId('sample-uploader-input-Bank'), sample);
    await waitFor(() => expect(screen.getByTestId('dry-run-run')).toBeEnabled());
    expect(screen.getByTestId('dry-run-source-Bank')).toHaveTextContent('bank.csv');
    expect(screen.queryByTestId('dry-run-file-input')).not.toBeInTheDocument();
    await user.click(screen.getByTestId('dry-run-run'));
    await waitFor(() => expect(api.intakeDryRun).toHaveBeenCalledWith('s-bank', {
      expected: null, goldenKeys: '', goldenTolerance: '',
    }));
  });

  it('renders direct fan-in uploaders independently and focuses their group from the shared CTA', async () => {
    const user = userEvent.setup();
    vi.mocked(api.intakeSampleColumns).mockResolvedValue({
      columns: ['ID'],
      slot: { __slot__: 'intake:Right', files: [{ filename: 'right.csv', columns: ['ID'] }], columns: ['ID'] },
    });
    const transforms: IntakeTransform[] = [{
      op: 'reconcile', left_ref: 'Left', right_ref: 'Right', params: { key: [] },
    }];
    render(<OpChainEditor sessionId="s-fan-in" transforms={transforms} intake={{
      sources: [
        { name: 'Left', role: 'input', kind: 'file', content_kind: 'table' },
        { name: 'Right', role: 'input', kind: 'file', content_kind: 'table' },
      ],
      transforms,
    }} sampleColumns={{}} />, { wrapper });

    expect(screen.getByTestId('sample-uploader-Left')).toBeInTheDocument();
    expect(screen.getByTestId('sample-uploader-Right')).toBeInTheDocument();
    const leftClick = vi.spyOn(screen.getByTestId('sample-uploader-input-Left'), 'click');
    const rightClick = vi.spyOn(screen.getByTestId('sample-uploader-input-Right'), 'click');
    await user.click(screen.getByTestId('op-reconcile-key-0-upload-cta'));
    expect(screen.getByTestId('source-uploader-group-0')).toHaveFocus();
    expect(leftClick).not.toHaveBeenCalled();
    expect(rightClick).not.toHaveBeenCalled();
    const rightFile = new File(['ID\n1'], 'right.csv', { type: 'text/csv' });
    await user.upload(screen.getByTestId('sample-uploader-input-Right'), rightFile);
    await waitFor(() => expect(api.intakeSampleColumns).toHaveBeenCalledWith(
      's-fan-in', rightFile, 'intake:Right', 'Right',
    ));
  });

  it('infers join keys from exact persisted source names after resume', async () => {
    vi.mocked(api.intakeInferJoin).mockResolvedValue({ candidates: [], pre_join_aggregate: null });
    const transforms: IntakeTransform[] = [{
      op: 'join', left_ref: 'Left', right_ref: 'Right', params: { on: [] },
    }];
    render(<OpChainEditor sessionId="s-resume" transforms={transforms} intake={{
      sources: [
        { name: 'Left', role: 'input', kind: 'file', content_kind: 'table' },
        { name: 'Right', role: 'input', kind: 'file', content_kind: 'table' },
      ], transforms,
    }} sampleColumns={{}} sourceSamples={{
      Left: { kind: 'upload', content_kind: 'table', files: [
        { sample_id: 'l1', filename: 'same.csv', sha256: 'left', size_bytes: 10 },
      ] },
      Right: { kind: 'upload', content_kind: 'table', files: [
        { sample_id: 'r1', filename: 'same.csv', sha256: 'right', size_bytes: 10 },
      ] },
    }} />, { wrapper });
    await userEvent.setup().click(screen.getByTestId('join-suggest-run'));
    await waitFor(() => expect(api.intakeInferJoin).toHaveBeenCalledWith('s-resume', 'Left', 'Right'));
  });

  it('keeps the one-source CTA opening its sole file picker', async () => {
    const user = userEvent.setup();
    const transforms: IntakeTransform[] = [{ op: 'reconcile', from_ref: 'Only', params: { key: [] } }];
    render(<OpChainEditor sessionId="s-sole" transforms={transforms} intake={{
      sources: [{ name: 'Only', role: 'input', kind: 'file', content_kind: 'table' }], transforms,
    }} sampleColumns={{}} />, { wrapper });
    const input = screen.getByTestId('sample-uploader-input-Only');
    const click = vi.spyOn(input, 'click');
    await user.click(screen.getByTestId('op-reconcile-key-0-upload-cta'));
    expect(click).toHaveBeenCalledOnce();
  });
});

describe('intake source contract resolution', () => {
  it('binds an omitted from_ref only when there is exactly one document input', () => {
    expect(resolveIntakeSourceContracts([{ op: 'normalize', params: {} }], { sources: [
      { name: 'Document', role: 'input', content_kind: 'document' },
      { name: 'Output', role: 'output' },
    ] })).toEqual([[{
      sourceName: 'Document', contentKind: 'document', inputMode: 'configured', url: undefined,
    }]]);
  });

  it('fails closed instead of falling back to the table uploader for an ambiguous source', () => {
    expect(resolveIntakeSourceContracts([{ op: 'normalize', params: {} }], { sources: [
      { name: 'A', role: 'input', content_kind: 'document' }, { name: 'B', role: 'input' },
    ] })).toEqual([[]]);
  });

  it('uses the explicit input ref and never resolves an output as an upload source', () => {
    expect(resolveIntakeSourceContracts([{ op: 'normalize', from_ref: 'Table', params: {} }], { sources: [
      { name: 'Document', role: 'input', content_kind: 'document' },
      { name: 'Table', role: 'input', content_kind: 'table' },
      { name: 'Table result', role: 'output', content_kind: 'document' },
    ] })).toEqual([[{
      sourceName: 'Table', contentKind: 'table', inputMode: 'configured', url: undefined,
    }]]);
  });

  it('derives URL versus upload controls from the source contract', () => {
    const ops = [{ op: 'normalize', from_ref: 'Web', params: {} }];
    expect(resolveIntakeSourceContracts(ops, { sources: [{
      name: 'Web', role: 'input', kind: 'api', content_kind: 'document', url: 'https://x.test',
    }] })[0][0]).toMatchObject({ inputMode: 'url', url: 'https://x.test' });
    expect(resolveIntakeSourceContracts(ops, { sources: [{
      name: 'Web', role: 'input', kind: 'file', content_kind: 'document',
    }] })[0][0]).toMatchObject({ inputMode: 'upload' });
  });

  it.each(['reconcile', 'join'])('resolves every explicit source for direct %s fan-in', (op) => {
    expect(resolveIntakeSourceContracts([{
      op, left_ref: 'Left', right_ref: 'Right', params: {},
    }], { sources: [
      { name: 'Left', role: 'input', kind: 'file' },
      { name: 'Right', role: 'input', kind: 'file' },
    ] })[0].map((contract) => contract.sourceName)).toEqual(['Left', 'Right']);
  });

  it('assigns a repeated source only to its first consumer', () => {
    const source = { sourceName: 'A', contentKind: 'table' as const, inputMode: 'upload' as const };
    expect(firstConsumerSourceContracts([[source], [source]])).toEqual([[source], []]);
  });
});

describe('intake uploader opener bridge', () => {
  it('does not invoke a stale opener after its uploader unregisters', () => {
    const { result } = renderHook(() => useIntakeOpOpeners());
    const open = vi.fn();
    const register = result.current.getRegistrar(1);
    register(open);
    result.current.onUploadHint(1);
    expect(open).toHaveBeenCalledOnce();

    register(undefined);
    result.current.onUploadHint(1);
    expect(open).toHaveBeenCalledOnce();
  });
});
