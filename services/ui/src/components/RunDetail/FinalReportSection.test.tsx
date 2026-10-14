import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { FinalReportSection } from './FinalReportSection';

/**
 * Boundary guard for the perf empty-frame seam (Fix A): a 0-row report's frame is
 * serialized by ``jsonsafe_outputs`` as a column-preserving FRAME-ENVELOPE
 * (``{ __kind__: 'agentops.frame_envelope/v1', columns, records: [] }``), NOT a bare
 * ``[]``. The section must still DETECT such a report and render its empty-state
 * (it previously required ``Array.isArray(frame)`` → an empty report rendered nothing).
 */
const FRAME_ENVELOPE_KIND = 'agentops.frame_envelope/v1';

function renderSection(outputs: Record<string, unknown> | null) {
  return render(
    <IntlProvider locale="vi" messages={{}}>
      <FinalReportSection outputs={outputs} />
    </IntlProvider>,
  );
}

describe('FinalReportSection', () => {
  it('renders a table for a non-empty report (frame as a records array)', () => {
    renderSection({
      report_step: {
        report: {
          columns: ['a', 'b'],
          frame: [
            { a: 1, b: 2 },
            { a: 3, b: 4 },
          ],
          filename: 'r.csv',
          row_count: 2,
        },
      },
    });
    expect(screen.getByTestId('run-result-table')).toBeInTheDocument();
    expect(screen.getByTestId('run-result-row-count')).toHaveTextContent('2');
    // Column headers come from the report's columns list.
    expect(screen.getByText('a')).toBeInTheDocument();
    expect(screen.getByText('b')).toBeInTheDocument();
  });

  it('renders the empty-state for an EMPTY report whose frame is a frame-envelope', () => {
    renderSection({
      report_step: {
        report: {
          columns: ['a', 'b'],
          frame: { __kind__: FRAME_ENVELOPE_KIND, columns: ['a', 'b'], records: [] },
          filename: 'r.csv',
          row_count: 0,
        },
      },
    });
    // Detected as a report (the section renders) and shows the empty-state — NOT nothing.
    expect(screen.getByTestId('run-result-section')).toBeInTheDocument();
    expect(screen.getByText('Báo cáo không có dòng dữ liệu nào.')).toBeInTheDocument();
    expect(screen.queryByTestId('run-result-table')).not.toBeInTheDocument();
  });

  it('renders nothing when there is no report-shaped output', () => {
    const { container } = renderSection({
      some_step: { rows: [{ a: 1 }] }, // a bare records list, not a report artifact
    });
    expect(container).toBeEmptyDOMElement();
  });

  it('does not mistake a bare top-level frame-envelope for a report', () => {
    // An intermediate empty-frame step output is itself an envelope and carries NO
    // `frame` field of its own → it must not be picked up as the final report.
    const { container } = renderSection({
      transform_step: {
        out: { __kind__: FRAME_ENVELOPE_KIND, columns: ['x'], records: [] },
      },
    });
    expect(container).toBeEmptyDOMElement();
  });

  it('renders every inline deliverable across report outputs while keeping the first frame table', () => {
    renderSection({
      report_output_0: {
        report: {
          columns: ['name'],
          frame: [{ name: 'Nguyễn Văn A' }],
          row_count: 1,
          deliverables: [
            { channel: 'download', format: 'xlsx', text: null },
          ],
        },
      },
      report_output_1: {
        report: {
          columns: ['name'],
          frame: [{ name: 'Nguyễn Văn A' }],
          row_count: 1,
          deliverables: [
            { channel: 'inline', format: 'md', text: '# Kết quả Markdown' },
          ],
        },
      },
      report_output_2: {
        report: {
          columns: ['name'],
          frame: [{ name: 'Nguyễn Văn A' }],
          row_count: 1,
          deliverables: [
            { channel: 'inline', format: 'text', text: 'Kết quả văn bản' },
          ],
        },
      },
    });

    expect(screen.getByTestId('run-result-table')).toBeInTheDocument();
    expect(screen.getAllByTestId('run-result-inline-deliverable')).toHaveLength(2);
    expect(screen.getByText('# Kết quả Markdown')).toBeInTheDocument();
    expect(screen.getByText('Kết quả văn bản')).toBeInTheDocument();
    expect(screen.queryByText('xlsx')).not.toBeInTheDocument();
  });
});
