// R-04/R-06 render coverage for the Đầu vào → Thao tác → Đầu ra presentation +
// the describeOp fallback. Pure component tests — no API, no router.
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import { AgentIOFlow, describeOp } from '@/components/builder/AgentIOFlow';
import type { AgentSpec } from '@/types/agent-spec';

function renderFlow(spec: AgentSpec) {
  return render(
    <IntlProvider locale="vi" messages={enMessages as Record<string, string>}>
      <AgentIOFlow spec={spec} />
    </IntlProvider>,
  );
}

const BASE: AgentSpec = {
  agent_id: 'an_minh',
  name: 'An Minh',
  archetype: 'transform',
  mission: 'lọc theo ký hiệu',
  inputs: [{ name: 'cqt', type: 'file[]', source: 'user' }],
  outputs: [{ name: 'an_minh_out', type: 'table', schema: { txn_id: 'string' } }],
  operations: [
    {
      id: 'op_0_merge', kind: 'merge', input_ref: 'cqt',
      params: { mode: 'concat', expected_parts: 6, on_missing_part: 'fail', dedupe_key: ['txn_id'] },
      description: 'Gộp 6 file đầu vào.', source_br: [],
    },
    {
      id: 'op_1_transform', kind: 'transform', input_ref: 'op_0_merge.output',
      params: { rules: [{ type: 'keep_rows', predicate: 'expr: True' }] },
      description: 'Lọc theo ký hiệu.', source_br: ['BR-05'],
    },
  ],
  acceptance_criteria: [
    { id: 'AC-schema', kind: 'output_schema', expect: 'output matches declared schema' },
    { id: 'AC-BR-05', kind: 'custom', expect: 'BR BR-05 satisfied', source_br: ['BR-05'] },
  ],
  version: 1,
};

describe('AgentIOFlow', () => {
  it('renders the three I→T→O blocks with input/output names', () => {
    renderFlow(BASE);
    expect(screen.getByTestId('agent-io-flow')).toBeInTheDocument();
    expect(screen.getByText('cqt')).toBeInTheDocument();
    expect(screen.getByText('an_minh_out')).toBeInTheDocument();
    // operations numbered
    expect(screen.getByTestId('io-op-0')).toHaveTextContent('Gộp 6 file đầu vào.');
    expect(screen.getByTestId('io-op-1')).toHaveTextContent('Lọc theo ký hiệu.');
  });

  it('surfaces multi-file + merge config (expected parts, dedupe key) on a file[] input', () => {
    renderFlow(BASE);
    // the input row shows the merge part-count + dedupe key (R-06)
    const flow = screen.getByTestId('agent-io-flow');
    expect(flow).toHaveTextContent('6');
    expect(flow).toHaveTextContent('txn_id');
  });

  it('shows BR chips + acceptance criteria tracing the right BR', () => {
    renderFlow(BASE);
    expect(screen.getAllByText('BR-05').length).toBeGreaterThan(0);
    expect(screen.getByText('AC-BR-05')).toBeInTheDocument();
  });

  it('falls back to describeOp when an op has no description', () => {
    const spec: AgentSpec = {
      ...BASE,
      operations: [
        { id: 'op_0_reconcile', kind: 'reconcile', params: { left_ref: 'a', right_ref: 'b', key: ['id'] } },
      ],
    };
    renderFlow(spec);
    // describeOp('reconcile', {key:['id']}) → "Đối soát theo khóa id"
    expect(screen.getByTestId('io-op-0')).toHaveTextContent('Đối soát theo khóa id');
  });

  it('promotes an unrefined no-op to a VISIBLE must-resolve state (R-05, no-silent)', () => {
    const spec: AgentSpec = {
      ...BASE,
      operations: [
        {
          id: 'op_needs_detail', kind: 'detect',
          params: { checks: [{ id: 'needs_detail', predicate: 'expr: False', severity: 'error' }] },
          description: '⚠ Chưa sinh được chi tiết thao tác — cần bổ sung trước khi kích hoạt.',
          source_br: [],
        },
      ],
    };
    renderFlow(spec);
    const row = screen.getByTestId('io-op-0');
    expect(row).toHaveTextContent('Chưa sinh được chi tiết');
    // R-05: it is no longer a quiet amber hint — the row is flagged needs-refinement and
    // carries an explicit "cần làm rõ — chưa thể kích hoạt" must-resolve line.
    expect(row).toHaveAttribute('data-needs-refinement', 'true');
    expect(screen.getByTestId('io-op-needs-refinement-0')).toBeInTheDocument();
  });

  it('does NOT flag a fully-refined op as needs-refinement', () => {
    renderFlow(BASE); // BASE ops are concrete (merge + transform), neither is a placeholder
    expect(screen.getByTestId('io-op-0')).toHaveAttribute('data-needs-refinement', 'false');
    expect(screen.queryByTestId('io-op-needs-refinement-0')).toBeNull();
  });

  it('matches the merge op to its input via input_ref across multiple file[] inputs', () => {
    const spec: AgentSpec = {
      ...BASE,
      inputs: [
        { name: 'cqt', type: 'file[]', source: 'user' },
        { name: 'bank', type: 'file[]', source: 'user' },
      ],
      operations: [
        { id: 'm_cqt', kind: 'merge', input_ref: 'cqt', params: { expected_parts: 6, dedupe_key: ['txn_id'] } },
        { id: 'm_bank', kind: 'merge', input_ref: 'bank', params: { expected_parts: 3, dedupe_key: ['ref'] } },
      ],
    };
    renderFlow(spec);
    // Each input row shows ITS OWN merge count — not the first merge's count for both.
    expect(screen.getByText('cqt').closest('div')?.parentElement).toHaveTextContent('6');
    expect(screen.getByText('bank').closest('div')?.parentElement).toHaveTextContent('3');
  });

  it('matches a multi-source merge whose input_ref is a LIST of inputs', () => {
    const spec: AgentSpec = {
      ...BASE,
      inputs: [
        { name: 'bi', type: 'file[]', source: 'user' },
        { name: 'cqt', type: 'file[]', source: 'user' },
      ],
      // one merge concatenating BOTH sources (input_ref is a list, expected_parts=2)
      operations: [
        { id: 'm_all', kind: 'merge', input_ref: ['bi', 'cqt'], params: { expected_parts: 2 } },
      ],
    };
    renderFlow(spec);
    // Both input rows resolve to the same list-merge (count 2) — the list ref matches each.
    expect(screen.getByText('bi').closest('div')?.parentElement).toHaveTextContent('2');
    expect(screen.getByText('cqt').closest('div')?.parentElement).toHaveTextContent('2');
  });

  it('renders "Gộp nhiều file" without a wrong count when no merge matches the input', () => {
    const spec: AgentSpec = {
      ...BASE,
      inputs: [
        { name: 'cqt', type: 'file[]', source: 'user' },
        { name: 'bank', type: 'file[]', source: 'user' },
      ],
      // Only one merge, referencing cqt; bank has no matching merge → generic phrase, no count.
      operations: [
        { id: 'm_cqt', kind: 'merge', input_ref: 'cqt', params: { expected_parts: 6 } },
      ],
    };
    renderFlow(spec);
    const bankRow = screen.getByText('bank').closest('div')?.parentElement as HTMLElement;
    // The provider loads enMessages → agent_io.merge_many renders its English text.
    expect(bankRow).toHaveTextContent('Merge multiple files');
    // bank must NOT inherit cqt's count of 6.
    expect(bankRow).not.toHaveTextContent('6');
  });

  it('is null-safe with empty inputs/operations/outputs', () => {
    const spec: AgentSpec = { ...BASE, inputs: [], operations: [], outputs: [], acceptance_criteria: [] };
    expect(() => renderFlow(spec)).not.toThrow();
    expect(screen.getByTestId('agent-io-flow')).toBeInTheDocument();
  });

  it('does NOT crash when the served spec OMITS arrays (a sparse reconcile spec has no acceptance_criteria)', () => {
    // A sparse reconcile agent_spec is served WITHOUT `acceptance_criteria` (and a sparse
    // spec can omit inputs/outputs). Reading `.length`/`.map` on undefined would white-screen
    // the panel (ErrorBoundary) — AgentIOFlow must tolerate missing arrays.
    const partial = {
      agent_id: 'reconcile_bi_cqt', name: 'BI ↔ CQT', archetype: 'reconcile', mission: 'm',
      inputs: [{ name: 'bi', type: 'table' }],
      outputs: [{ name: 'ds', type: 'table' }],
      operations: [{
        id: 'recon', kind: 'reconcile',
        params: { left_ref: 'bi_agg', right_ref: 'cqt_agg', key: ['MAP'], compare_fields: ['NetAmount'], tolerance: 100, on_mismatch: 'flag' },
      }],
      version: 1,
      // acceptance_criteria intentionally ABSENT (undefined) — the bug repro.
    } as unknown as AgentSpec;
    expect(() => renderFlow(partial)).not.toThrow();
    expect(screen.getByTestId('agent-io-flow')).toBeInTheDocument();
    expect(screen.getByTestId('io-op-0')).toHaveTextContent('Đối soát theo khóa MAP');
  });
});

describe('describeOp', () => {
  it('produces readable Vietnamese for each kind', () => {
    expect(describeOp('merge', { expected_parts: 6, dedupe_key: ['k'] })).toBe('Gộp 6 file, khử trùng lặp theo k');
    expect(describeOp('merge', {})).toBe('Gộp nhiều file');
    expect(describeOp('transform', { rules: [{ type: 'keep_rows' }, { type: 'dedupe' }] })).toContain('Lọc bản ghi');
    expect(describeOp('reconcile', { key: ['id'] })).toBe('Đối soát theo khóa id');
    expect(describeOp('detect', { checks: [{ id: 'a' }, { id: 'b' }] })).toBe('Kiểm tra 2 điều kiện');
    expect(describeOp('report', { format: 'xlsx' })).toBe('Xuất báo cáo xlsx');
    expect(describeOp('fetch', { source: 'upload' })).toBe('Thu thập dữ liệu (upload)');
    expect(describeOp('aggregate', { group_by: ['shop'] })).toBe('Tổng hợp theo shop');
    expect(describeOp('pivot', { index: ['store'] })).toBe('Xoay bảng chéo theo store');
    // unpivot: id_vars count + explicit value_vars count. "1 cột giữ, 3 cột bung".
    expect(
      describeOp('unpivot', { id_vars: ['Mã NV'], value_vars: ['d1', 'd2', 'd3'] }),
    ).toBe('Bung bảng ngang thành dọc (1 cột giữ, 3 cột bung)');
    // unpivot with auto value_vars (empty/absent) → "các cột còn lại".
    expect(
      describeOp('unpivot', { id_vars: ['Mã NV'] }),
    ).toBe('Bung bảng ngang thành dọc (1 cột giữ, các cột còn lại bung)');
  });

  it('never throws and never renders [object Object] / undefined on malformed params', () => {
    // missing params entirely
    expect(() => describeOp('merge')).not.toThrow();
    expect(() => describeOp('transform')).not.toThrow();
    // params with wrong-typed fields
    const weird = { rules: null, key: { a: 1 }, group_by: { x: 1 }, checks: 'nope', expected_parts: undefined };
    for (const k of ['merge', 'transform', 'reconcile', 'detect', 'report', 'fetch', 'aggregate', 'pivot', 'unpivot']) {
      const out = describeOp(k, weird as unknown as Record<string, unknown>);
      expect(out).not.toContain('[object Object]');
      expect(out).not.toContain('undefined');
      expect(typeof out).toBe('string');
      expect(out.length).toBeGreaterThan(0);
    }
    // unknown kind → echoes the kind, no throw
    expect(describeOp('totally_unknown', {})).toBe('totally_unknown');
  });
});
