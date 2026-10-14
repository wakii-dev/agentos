// spec excel-multi-sheet-selection R-3/R-4/OQ-2 (T-8): the sheet_choice row of the
// "Cần bạn xác nhận" panel and the sample uploader's sheet notice.
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import type { Unresolved } from '@/lib/api';
import { UnresolvedPanel, gapFilled } from '@/pages-next/teamCreation/UnresolvedPanel';
import { SampleUploader } from '@/pages-next/teamCreation/OpRowPartsSampleUploader';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

const sheetGap: Unresolved = {
  step_id: 'S1', transform_index: -1, source_index: 0, kind: 'sheet_choice',
  label: "Tệp của nguồn 'Tăng ca' có nhiều sheet", field: 'sheets',
  options: ['Danh bạ', 'Tăng ca Tháng 8', 'Biểu mẫu'], multi: true, reason: 'multi',
  pattern_suggestions: { 'Tăng ca Tháng 8': 'Tăng ca Tháng *' },
};

const intakeWith = (source: Record<string, unknown>) => ({
  sources: [{ name: 'Tăng ca', kind: 'file', role: 'input', ...source }],
  transforms: [],
});

function renderPanel(intake: Record<string, unknown>, onResolveSheets = vi.fn()) {
  render(
    <UnresolvedPanel
      unresolved={[sheetGap]}
      intake={intake}
      columns={[]}
      onResolveSource={vi.fn()}
      onResolveUnion={vi.fn()}
      onResolveJoin={vi.fn()}
      onResolveSheets={onResolveSheets}
      onApply={vi.fn()}
    />,
    { wrapper },
  );
  return onResolveSheets;
}

describe('sheet_choice gap', () => {
  it('is filled only when every chosen sheet is an offered option', () => {
    expect(gapFilled(sheetGap, intakeWith({}))).toBe(false);
    expect(gapFilled(sheetGap, intakeWith({ sheets: ['Danh bạ'] }))).toBe(true);
    expect(gapFilled(sheetGap, intakeWith({ sheets: ['Không có'] }))).toBe(false);
  });

  it('ticking a sheet stages the picks in workbook order', async () => {
    const onResolveSheets = renderPanel(intakeWith({ sheets: ['Biểu mẫu'] }));
    await userEvent.click(screen.getByTestId('unresolved-sheet-S1-Danh bạ'));
    expect(onResolveSheets).toHaveBeenCalledWith(sheetGap, ['Danh bạ', 'Biểu mẫu'], {});
    expect(screen.queryByTestId('unresolved-unknown--1')).toBeNull();
  });

  it('offers the period pattern only for a chosen sheet that has a suggestion', async () => {
    const onResolveSheets = renderPanel(intakeWith({ sheets: ['Tăng ca Tháng 8', 'Danh bạ'] }));
    expect(screen.queryByTestId('unresolved-sheet-pattern-S1-Danh bạ')).toBeNull();
    await userEvent.click(screen.getByTestId('unresolved-sheet-pattern-S1-Tăng ca Tháng 8'));
    expect(onResolveSheets).toHaveBeenCalledWith(
      sheetGap, ['Tăng ca Tháng 8', 'Danh bạ'], { 'Tăng ca Tháng 8': 'Tăng ca Tháng *' },
    );
  });
});

describe('SampleUploader sheet notice', () => {
  it('names the sheet used, or says a pick is pending for a multi-sheet file', () => {
    const { rerender } = render(
      <SampleUploader sourceName="Tăng ca" detected={['A']} onFile={vi.fn()} sheetUsed="Danh bạ" sheetCount={1} />,
      { wrapper },
    );
    expect(screen.getByTestId('sample-uploader-sheet-Tăng ca').textContent).toContain('Danh bạ');
    rerender(<SampleUploader sourceName="Tăng ca" detected={[]} onFile={vi.fn()} sheetUsed={null} sheetCount={3} />);
    expect(screen.getByTestId('sample-uploader-sheet-Tăng ca').textContent).toContain('3');
  });

  it('shows no sheet notice for a CSV sample', () => {
    render(<SampleUploader sourceName="CSV" detected={['A']} onFile={vi.fn()} />, { wrapper });
    expect(screen.queryByTestId('sample-uploader-sheet-CSV')).toBeNull();
  });
});

describe('SampleUploader multi-sheet picker', () => {
  const names = ['Danh bạ', 'Tăng ca Tháng 9', 'Biểu mẫu'];

  it('ticking a second sheet sends BOTH, in workbook order', async () => {
    const onChooseSheet = vi.fn();
    render(
      <SampleUploader sourceName="Tăng ca" detected={['A']} onFile={vi.fn()}
        sheetNames={names} sheetUsed="Tăng ca Tháng 9" onChooseSheet={onChooseSheet} />,
      { wrapper },
    );
    await userEvent.click(screen.getByTestId('sample-uploader-sheet-Tăng ca-Danh bạ'));
    expect(onChooseSheet).toHaveBeenCalledWith(['Danh bạ', 'Tăng ca Tháng 9']);
  });

  it('names every sheet in use and never lets the last one be un-ticked', () => {
    render(
      <SampleUploader sourceName="Tăng ca" detected={['A']} onFile={vi.fn()} sheetNames={names}
        sheetUsed="Danh bạ" sheetsUsed={['Danh bạ', 'Tăng ca Tháng 9']} onChooseSheet={vi.fn()} />,
      { wrapper },
    );
    expect(screen.getByText(/Danh bạ, Tăng ca Tháng 9/)).toBeTruthy();
    expect((screen.getByTestId('sample-uploader-sheet-Tăng ca-Biểu mẫu') as HTMLInputElement).checked).toBe(false);
  });

  it('a single picked sheet cannot be un-ticked (no empty pick)', () => {
    render(
      <SampleUploader sourceName="Tăng ca" detected={['A']} onFile={vi.fn()} sheetNames={names}
        sheetUsed="Danh bạ" onChooseSheet={vi.fn()} />,
      { wrapper },
    );
    expect((screen.getByTestId('sample-uploader-sheet-Tăng ca-Danh bạ') as HTMLInputElement).disabled).toBe(true);
  });
});
