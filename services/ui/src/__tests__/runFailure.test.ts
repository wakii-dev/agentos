/**
 * runFailure (D4) — shared failure classifier extracted from RunDetail.
 * Covers category classification, agent-id recovery, and the node-level label
 * key mapping consumed by NeonAgentNode.
 */
import { describe, it, expect } from 'vitest';
import {
  mapErrorToCta,
  formatDatasetCompletenessFailure,
  agentIdFromReason,
  failureCategoryLabelKey,
} from '@/lib/runFailure';

describe('mapErrorToCta', () => {
  it('classifies not_runnable (highest precedence)', () => {
    expect(mapErrorToCta('NOT_RUNNABLE: workflow has no steps').category).toBe('not_runnable');
  });

  it('turns missing-date evidence into an actionable no-bypass message', () => {
    const raw = 'DATASET_PERIOD_INCOMPLETE: {"missing_dates":["2026-09-08","2026-09-09"]}';
    expect(formatDatasetCompletenessFailure(raw)).toBe(
      'Thiếu dữ liệu các ngày: 2026-09-08, 2026-09-09. Hãy fetch/backfill đủ dữ liệu rồi chạy lại.',
    );
    expect(mapErrorToCta(raw)).toEqual({
      reason: 'Thiếu dữ liệu các ngày: 2026-09-08, 2026-09-09. Hãy fetch/backfill đủ dữ liệu rồi chạy lại.',
      category: 'generic',
    });
  });

  it('classifies the session variants', () => {
    expect(mapErrorToCta('SESSION_EXPIRED').category).toBe('session');
    expect(mapErrorToCta('session expired').category).toBe('session');
    expect(mapErrorToCta('Session unavailable').category).toBe('session');
    expect(mapErrorToCta('bind a fresh login session at run start').category).toBe('session');
    expect(mapErrorToCta('session for step has no bound fetch agent').category).toBe('session');
    expect(mapErrorToCta('no bound report agent').category).toBe('session');
  });

  it('classifies permission', () => {
    expect(mapErrorToCta('Access denied').category).toBe('permission');
    expect(mapErrorToCta('403 Forbidden').category).toBe('permission');
    expect(mapErrorToCta('PermissionError: nope').category).toBe('permission');
  });

  it('falls back to generic and preserves the raw reason', () => {
    expect(mapErrorToCta('some unexpected boom').category).toBe('generic');
    expect(mapErrorToCta('some unexpected boom').reason).toBe('some unexpected boom');
  });

  it('handles null/undefined → generic with null reason', () => {
    expect(mapErrorToCta(null).category).toBe('generic');
    expect(mapErrorToCta(null).reason).toBeNull();
    expect(mapErrorToCta(undefined).category).toBe('generic');
  });
});

describe('agentIdFromReason', () => {
  it('extracts the quoted agent id', () => {
    expect(
      agentIdFromReason("no bound session for agent 'frt_sale_transaction_report' — bind one"),
    ).toBe('frt_sale_transaction_report');
    expect(agentIdFromReason('failed for agent "cqt_browser"')).toBe('cqt_browser');
  });

  it('returns undefined when there is no agent id', () => {
    expect(agentIdFromReason('generic failure')).toBeUndefined();
    expect(agentIdFromReason(null)).toBeUndefined();
    expect(agentIdFromReason(undefined)).toBeUndefined();
  });
});

describe('failureCategoryLabelKey', () => {
  it('maps every category to a neon.node.fail.* i18n key', () => {
    expect(failureCategoryLabelKey('session')).toBe('neon.node.fail.session');
    expect(failureCategoryLabelKey('permission')).toBe('neon.node.fail.permission');
    expect(failureCategoryLabelKey('not_runnable')).toBe('neon.node.fail.notRunnable');
    expect(failureCategoryLabelKey('generic')).toBe('neon.node.fail.generic');
  });
});
