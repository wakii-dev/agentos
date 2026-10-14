import { describe, it, expect } from 'vitest';
import type { IntlShape } from 'react-intl';
import { presentTrialError, friendlyTrialWhere, stripTrialWherePrefix } from './trial-errors';

// Minimal IntlShape stub: render the defaultMessage with {placeholder} interpolation.
const intl = {
  formatMessage: (
    d: { id: string; defaultMessage: string },
    values?: Record<string, unknown>,
  ) =>
    d.defaultMessage.replace(/\{(\w+)\}/g, (_m, k) =>
      values && k in values ? String(values[k]) : `{${k}}`,
    ),
} as unknown as IntlShape;

describe('presentTrialError', () => {
  it('aggregate column error → friendly + did-you-mean + available cols + open_spec CTA', () => {
    const r = presentTrialError(
      {
        error_code: 'aggregate',
        op_id: 'op_group_2',
        available_columns: ['Tỉnh/Thành Phố', 'Thành tiền trước VAT', 'Tổng giá vốn trước VAT'],
        did_you_mean: 'Thành tiền trước VAT',
        detail: "[op_group_2:aggregate] aggregation field 'Tổng thành tiền trước VAT' absent",
      },
      intl,
    );
    expect(r).not.toBeNull();
    expect(r!.ctaKind).toBe('open_spec');
    expect(r!.friendly).toContain('không có trong dữ liệu thật');
    expect(r!.friendly).toContain('Thành tiền trước VAT'); // did-you-mean
    expect(r!.friendly).toContain('Cột hiện có:'); // available list
    // raw detail kept, prefix stripped
    expect(r!.detail).toContain('aggregation field');
    expect(r!.detail!.startsWith('[')).toBe(false);
  });

  it('missing date format (R-7/OQ-1) → names the columns + open_spec CTA, not "column not found"', () => {
    const r = presentTrialError(
      {
        error_code: 'derive_column',
        op_id: 'op_derive_1',
        missing_date_formats: ['ts', 'ra'],
        detail: "[op_derive_1:derive_column] cột 'ts' đang là dạng chữ và chưa có định dạng ngày",
      },
      intl,
    );
    expect(r).not.toBeNull();
    expect(r!.ctaKind).toBe('open_spec');
    expect(r!.friendly).toContain('ts');
    expect(r!.friendly).toContain('ra');
    // Must be the specific "enter a format" message, NOT the generic column-not-found one.
    expect(r!.friendly).not.toContain('không có trong dữ liệu');
  });

  it('fetch not ready → friendly + reteach CTA', () => {
    const r = presentTrialError(
      { error_code: 'fetch', op_id: 'op_fetch_x', detail: 'fetch source=recording requires live capability' },
      intl,
    );
    expect(r!.ctaKind).toBe('reteach');
    expect(r!.friendly).toContain('Ghi lại');
  });

  it('session unavailable → friendly + bind_session CTA carrying the agent id', () => {
    const r = presentTrialError(
      {
        error_code: 'session', op_id: 'op_fetch_0', agent_id: 'frt_sale_report',
        recording_id: 'rec_real_abc', detail: "recording replay for agent 'frt_sale_report' has no bound login session",
      },
      intl,
    );
    expect(r!.ctaKind).toBe('bind_session');
    expect(r!.agentId).toBe('frt_sale_report'); // bind CTA targets the right step
    expect(r!.friendly).toContain('Phiên đăng nhập'); // plain VI "what is wrong"
    expect(r!.detail).toContain('no bound login session'); // raw kept for the disclosure
  });

  it('recording_replay failed → friendly (ran but no file) + reteach CTA, NOT bind', () => {
    const r = presentTrialError(
      { error_code: 'recording_replay', op_id: 'op_fetch_0', detail: 'replayed but downloaded no file' },
      intl,
    );
    expect(r!.ctaKind).toBe('reteach');
    expect(r!.friendly).toContain('Bản ghi đã chạy'); // "the recording ran but…"
    expect(r!.agentId).toBeUndefined();
  });

  it('llm_generate → mock note, no CTA', () => {
    const r = presentTrialError({ error_code: 'llm_generate', detail: '[x:llm_generate] mock' }, intl);
    expect(r!.ctaKind).toBeUndefined();
    expect(r!.friendly).toContain('mô phỏng');
  });

  it('unknown kind → prefix-stripped detail as the message', () => {
    const r = presentTrialError({ error_code: 'EXEC_ERROR', detail: '[op_1:weird] something broke' }, intl);
    expect(r!.friendly).toBe('something broke'); // [op_1:weird] prefix stripped
    expect(r!.ctaKind).toBeUndefined();
  });

  it('null meta → null', () => {
    expect(presentTrialError(null, intl)).toBeNull();
    expect(presentTrialError(undefined, intl)).toBeNull();
  });
});

// ── TD-0031: the trial not-ready verdict must never leak the raw ``step:<id>:op:<id>``
// location — spec intake-branch-wiring-trial-gate R-4. ────────────────────────────────
describe('friendlyTrialWhere', () => {
  const names = { transform_3_derive: 'An Hương', report_output: 'An Long' };
  const ordinals = { transform_3_derive: 6, report_output: 7 };

  it('maps step:<agent>:op:<op> → "<persona> (bước N)"', () => {
    expect(friendlyTrialWhere('step:transform_3_derive:op:op_derive_3', names, ordinals)).toBe('An Hương (bước 6)');
    expect(friendlyTrialWhere('step:report_output:op:report_file', names, ordinals)).toBe('An Long (bước 7)');
  });

  it('maps a bare step:<agent> (no :op:) too', () => {
    expect(friendlyTrialWhere('step:report_output', names, ordinals)).toBe('An Long (bước 7)');
  });

  it('drops the step ordinal when the agent has no graph node', () => {
    expect(friendlyTrialWhere('step:transform_3_derive:op:x', names, {})).toBe('An Hương');
  });

  it('returns null for an unknown agent id (caller hides the raw token)', () => {
    expect(friendlyTrialWhere('step:ghost:op:op_x', names, ordinals)).toBeNull();
  });

  it('returns null for a non-step token or empty input', () => {
    expect(friendlyTrialWhere('/agents/0/ops/0', names, ordinals)).toBeNull();
    expect(friendlyTrialWhere('', names, ordinals)).toBeNull();
    expect(friendlyTrialWhere(undefined, names, ordinals)).toBeNull();
  });
});

describe('stripTrialWherePrefix', () => {
  it('strips a step:<id>:op:<id>: prefix from a detail message', () => {
    expect(stripTrialWherePrefix('step:transform_3_derive:op:op_derive_3: Có bước tham chiếu tới cột không có.'))
      .toBe('Có bước tham chiếu tới cột không có.');
  });

  it('strips a bare step:<id>: prefix', () => {
    expect(stripTrialWherePrefix('step:report_output: Cột phantom.')).toBe('Cột phantom.');
  });

  it('leaves a message with no location prefix unchanged', () => {
    expect(stripTrialWherePrefix('Đội nhóm chưa sẵn sàng.')).toBe('Đội nhóm chưa sẵn sàng.');
  });

  it('returns empty string for empty input', () => {
    expect(stripTrialWherePrefix('')).toBe('');
    expect(stripTrialWherePrefix(null)).toBe('');
  });
});
