import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { IntlProvider } from 'react-intl';
import { ReportFormatProvider } from '../ReportFormatContext';
import { ReportOutputPicker } from '../ReportOutputPicker';
import { unsupportedReportFormats } from '../reportFormats';
import type { AgentData } from '../draftReducer';
import viMessages from '@/i18n/vi.json';

const FORMATS = [
  { id: 'pdf', label_vi: 'PDF', label_en: 'PDF', channels: ['download'], extensions: ['pdf'] },
  { id: 'docx', label_vi: 'Word', label_en: 'Word', channels: ['download'], extensions: ['docx'] },
  { id: 'attachment', label_vi: 'Tệp gốc', label_en: 'Source file', channels: ['download'], extensions: [], passthrough: true, extension_locked: true },
];

function agent(format: string): AgentData {
  return {
    id: 'report_1', name: 'An Xuất Báo Cáo', archetype: 'report', mission: '', config_draft: {},
    agent_spec: {
      agent_id: 'report_1', name: 'An Xuất Báo Cáo', archetype: 'report', mission: '', version: 1,
      inputs: [], outputs: [], acceptance_criteria: [],
      operations: [{ id: 'op_report', kind: 'report', params: { deliverables: [{ channel: 'download', format, filename: `bao-cao.${format}` }] } }],
    },
  } as AgentData;
}

function view(format: string, onPatch = vi.fn(), filename?: string) {
  const params = agent(format).agent_spec!.operations[0].params!;
  if (filename) params.deliverables = [{ channel: 'download', format, filename }];
  return (
    <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
      <ReportFormatProvider formats={FORMATS}>
        <ReportOutputPicker index={0} op={{ op: 'report', params }} columns={[]} onPatch={onPatch} agentName="An Xuất Báo Cáo" />
      </ReportFormatProvider>
    </IntlProvider>
  );
}

describe('report output proposal validation', () => {
  it('shows a non-dismissible warning naming the requested format and report agent', () => {
    render(view('pages'));
    const warning = screen.getByTestId('report-format-warning-0');
    expect(warning).toHaveTextContent('pages');
    expect(warning).toHaveTextContent('An Xuất Báo Cáo');
    expect(warning).toHaveTextContent('PDF');
    expect(screen.queryByRole('button', { name: /dismiss|đóng|bỏ qua/i })).toBeNull();
  });

  it('clears the warning and trial gate only after DraftState carries a supported correction', () => {
    const before = agent('pages');
    expect(unsupportedReportFormats([before], FORMATS)).toHaveLength(1);
    const rendered = render(view('pages'));
    expect(screen.getByTestId('report-format-warning-0')).toBeInTheDocument();

    const after = agent('docx');
    expect(unsupportedReportFormats([after], FORMATS)).toEqual([]);
    rendered.rerender(view('docx'));
    expect(screen.queryByTestId('report-format-warning-0')).toBeNull();
  });

  it('locks attachment format and channel while showing the source suffix', () => {
    render(view('attachment', vi.fn(), 'ghi-am.Mp3'));

    expect(screen.getByTestId('op-report-format-0-0')).toHaveAttribute('data-disabled');
    expect(screen.getByTestId('op-report-channel-0-0')).toHaveAttribute('data-disabled');
    expect(screen.getByTestId('op-report-format-0-0')).toHaveTextContent('MP3');
    expect(screen.getByTestId('op-report-suffix-0-0')).toHaveTextContent('.Mp3');
    expect(screen.getByTestId('op-report-filename-0')).toHaveValue('ghi-am');
  });

  it('shows the localized source label when the attachment has no suffix', () => {
    render(view('attachment', vi.fn(), 'README'));

    expect(screen.getByTestId('op-report-format-0-0')).toHaveTextContent('Gốc');
    expect(screen.getByTestId('op-report-suffix-0-0')).toHaveTextContent('Gốc');
    expect(screen.getByTestId('op-report-filename-0')).toHaveValue('README');
  });

  it('edits only the attachment stem and preserves the exact source suffix', () => {
    // The stem field is a controlled input fed by DraftState in production; here
    // onPatch is a mock (no state feedback), so drive a single change event with
    // the full replacement stem (equivalent to select-all + retype) and assert the
    // composed filename keeps the exact source suffix.
    const onPatch = vi.fn();
    render(view('attachment', onPatch, 'ghi-am.Mp3'));

    const input = screen.getByTestId('op-report-filename-0');
    fireEvent.change(input, { target: { value: 'hop-thang-9' } });

    const lastPatch = onPatch.mock.calls.at(-1)?.[0];
    expect(lastPatch.deliverables[0]).toMatchObject({
      channel: 'download', format: 'attachment', filename: 'hop-thang-9.Mp3',
    });
  });

  it('keeps attachment add/remove behavior in the shared picker', async () => {
    const user = userEvent.setup();
    const onPatch = vi.fn();
    render(view('attachment', onPatch, 'ghi-am.mp3'));

    await user.click(screen.getByRole('button', { name: 'Xóa đầu ra' }));
    expect(onPatch).toHaveBeenLastCalledWith(expect.objectContaining({ deliverables: [] }));

    await user.click(screen.getByTestId('op-report-add-output-0'));
    expect(onPatch).toHaveBeenLastCalledWith(expect.objectContaining({
      deliverables: expect.arrayContaining([expect.objectContaining({ format: 'pdf' })]),
    }));
  });

  it('has no automated accessibility violations for an attachment output', async () => {
    const { container } = render(view('attachment', vi.fn(), 'ghi-am.mp3'));
    expect(await axe(container)).toHaveNoViolations();
  });
});

// Pins the BOTH halves of `changeFormat` that the MR!428 ← `ci` merge had to fuse in one
// expression: the binary-passthrough stem (ci) and the template drop (spec
// excel-multi-sheet-selection R-9). Neither side shipped a test on this line, so a future
// rebase could silently keep one half and lose the other.
describe('changeFormat fuses passthrough stem and template drop', () => {
  const TEMPLATE_FORMATS = [
    { id: 'xlsx', label_vi: 'Excel (.xlsx)', label_en: 'Excel (.xlsx)', channels: ['download'], extensions: ['xlsx'] },
    { id: 'csv', label_vi: 'CSV (.csv)', label_en: 'CSV (.csv)', channels: ['download'], extensions: ['csv'] },
    { id: 'attachment', label_vi: 'Tệp gốc', label_en: 'Source file', channels: ['download'], extensions: [], passthrough: true, extension_locked: true },
  ];

  function templateView(onPatch: ReturnType<typeof vi.fn>) {
    const params = {
      deliverables: [{
        channel: 'download', format: 'xlsx', filename: 'tang-ca.xlsx',
        template: { input: 'tang_ca.xlsx', sheet: 'Tăng ca Tháng 8' },
      }],
    };
    return (
      <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
        <ReportFormatProvider formats={TEMPLATE_FORMATS}>
          <ReportOutputPicker index={0} op={{ op: 'report', params }} columns={[]} onPatch={onPatch} agentName="An Xuất Báo Cáo" />
        </ReportFormatProvider>
      </IntlProvider>
    );
  }

  async function pickFormat(label: string) {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    await user.click(screen.getByTestId('op-report-format-0-0'));
    await user.click(await screen.findByRole('option', { name: label }));
  }

  it('drops the sheet template and strips the locked suffix when switching to attachment', async () => {
    const onPatch = vi.fn();
    render(templateView(onPatch));
    expect(screen.getByTestId('op-report-template-sheet-0-0')).toHaveValue('Tăng ca Tháng 8');

    await pickFormat('Tệp gốc');

    const item = onPatch.mock.calls.at(-1)?.[0].deliverables[0];
    expect(item).toEqual({ channel: 'download', format: 'attachment', filename: 'tang-ca' });
    expect(item.template).toBeUndefined();
  });

  it('drops the sheet template but keeps extension rewrite when switching to another writer format', async () => {
    const onPatch = vi.fn();
    render(templateView(onPatch));

    await pickFormat('CSV (.csv)');

    const item = onPatch.mock.calls.at(-1)?.[0].deliverables[0];
    expect(item).toEqual({ channel: 'download', format: 'csv', filename: 'tang-ca.csv' });
    expect(item.template).toBeUndefined();
  });
});
