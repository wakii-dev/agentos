/**
 * NeonAgentNode (P0) — the three live node states a user must read at a glance:
 *   running   → "ĐANG CHẠY" badge + spinner + a live mm:ss clock (D2)
 *   succeeded → a prominent result line from the BE summary + output indicator (D3)
 *   failed    → a classified category label + reason + "Xem chi tiết" (D4)
 *
 * Rendered inside ReactFlowProvider (NodeToolbar reads RF context) + IntlProvider.
 * Fake timers + a fixed system clock make the elapsed value deterministic.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import type { ComponentProps } from 'react';
import { render } from '@testing-library/react';
import { ReactFlowProvider } from '@xyflow/react';
import { IntlProvider } from 'react-intl';
import { NeonAgentNode } from '@/components/neon-flow/NeonAgentNode';
import type { AgentWorkNode, AgentStatus } from '@/types/agent-work';
import viMessages from '@/i18n/vi.json';

function makeNode(
  partial: Partial<AgentWorkNode> & { status: AgentStatus | string },
): AgentWorkNode {
  return {
    task_id: 't1',
    agent_id: 'automation_cqt_browser',
    display_name: 'An Quang',
    kind: 'reconcile',
    capability: 'reconcile.cqt',
    capability_label_vi: 'Đối soát BI vs CQT',
    ...partial,
  } as AgentWorkNode;
}

function renderNode(node: AgentWorkNode) {
  return render(
    <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
      <ReactFlowProvider>
        <NeonAgentNode
          {...({ data: { node } } as unknown as ComponentProps<typeof NeonAgentNode>)}
        />
      </ReactFlowProvider>
    </IntlProvider>,
  );
}

describe('NeonAgentNode — live states', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-06-29T10:00:00.000Z'));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('running → shows the ĐANG CHẠY badge + spinner + live elapsed clock', () => {
    const node = makeNode({ status: 'running', started_at: '2026-06-29T09:59:48.000Z' }); // 12s
    const { getByTestId, getByText } = renderNode(node);
    const running = getByTestId('neon-running');
    expect(running).toBeInTheDocument();
    // statusLabel "Đang chạy" (uppercased visually via CSS) is the badge text.
    expect(getByText('Đang chạy')).toBeInTheDocument();
    // Live clock = now(10:00:00) − started(09:59:48) = 12s → "00:12".
    expect(getByText('00:12')).toBeInTheDocument();
    // Spinner present + decorative.
    expect(running.querySelector('.neon-node__spinner')).not.toBeNull();
  });

  it('succeeded → shows the result line from summary and an output indicator', () => {
    const node = makeNode({
      task_id: 't2',
      status: 'succeeded',
      duration_ms: 2400,
      summary: 'reconciled: 128 dòng · report',
      output_ref: { type: 'artifact', ref: 'minio://x', filename: 'r.xlsx' },
    });
    const { getByTestId, getByText, getByLabelText } = renderNode(node);
    expect(getByTestId('neon-result')).toBeInTheDocument();
    expect(getByText('reconciled: 128 dòng · report')).toBeInTheDocument();
    // Paperclip output indicator carries an accessible label.
    expect(getByLabelText('Có kết quả đính kèm')).toBeInTheDocument();
  });

  it('succeeded WITHOUT output_ref → no output indicator', () => {
    const node = makeNode({
      task_id: 't3',
      status: 'succeeded',
      duration_ms: 1000,
      summary: 'đã xong',
    });
    const { queryByLabelText, getByTestId } = renderNode(node);
    expect(getByTestId('neon-result')).toBeInTheDocument();
    expect(queryByLabelText('Có kết quả đính kèm')).toBeNull();
  });

  it('failed → shows the classified category, reason, and a "Xem chi tiết" affordance', () => {
    const node = makeNode({
      task_id: 't4',
      status: 'failed',
      error: 'SESSION_EXPIRED: bound login session is unavailable',
      duration_ms: 1800,
    });
    const { getByTestId, getByText } = renderNode(node);
    expect(getByTestId('neon-error')).toBeInTheDocument();
    // session → short VI label "Phiên đăng nhập".
    expect(getByTestId('neon-error-category')).toHaveTextContent('Phiên đăng nhập');
    expect(getByText('SESSION_EXPIRED: bound login session is unavailable')).toBeInTheDocument();
    expect(getByText('Xem chi tiết')).toBeInTheDocument();
  });

  it('failed with a generic error → "Lỗi khác" category', () => {
    const node = makeNode({ task_id: 't5', status: 'failed', error: 'unexpected boom' });
    const { getByTestId } = renderNode(node);
    expect(getByTestId('neon-error-category')).toHaveTextContent('Lỗi khác');
    expect(getByTestId('neon-agent-t5')).toHaveAttribute('data-status', 'failed');
  });
});

describe('NeonAgentNode — mission line + step count (P1)', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-06-29T10:00:00.000Z'));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('shows the agent MISSION as the task line when present (conveys WHAT it does)', () => {
    const node = makeNode({
      status: 'pending',
      mission: 'Đối soát doanh thu BI với tờ khai CQT theo mã cửa hàng',
    });
    const { getByTestId } = renderNode(node);
    const sub = getByTestId('neon-mission');
    expect(sub).toHaveTextContent('Đối soát doanh thu BI với tờ khai CQT theo mã cửa hàng');
    // Full text is also available via the title attribute (hover for long names).
    expect(sub).toHaveAttribute('title', 'Đối soát doanh thu BI với tờ khai CQT theo mã cửa hàng');
  });

  it('falls back to the capability label when no mission is set (back-compat)', () => {
    const node = makeNode({ status: 'pending' }); // makeNode → capability_label_vi
    expect(renderNode(node).getByTestId('neon-mission')).toHaveTextContent('Đối soát BI vs CQT');
  });

  it('running → shows "N bước" from planned_op_count', () => {
    const node = makeNode({
      status: 'running',
      started_at: '2026-06-29T09:59:48.000Z',
      planned_op_count: 3,
    });
    const { getByTestId } = renderNode(node);
    expect(getByTestId('neon-steps')).toHaveTextContent('3 bước');
  });

  it('running WITHOUT planned_op_count → no step-count hint', () => {
    const node = makeNode({ status: 'running', started_at: '2026-06-29T09:59:48.000Z' });
    const { queryByTestId } = renderNode(node);
    expect(queryByTestId('neon-steps')).toBeNull();
  });
});
