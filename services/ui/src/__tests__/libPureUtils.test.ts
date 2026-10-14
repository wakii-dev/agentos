/**
 * Unit coverage for a cluster of small pure lib utilities that had no dedicated
 * tests: avatarUtils (avatarColor / initials), capabilityLabels (capabilityLabelVi),
 * workflowLabels (workflowDisplayNameVi), permissions (canWrite + WRITE_ROLES),
 * and insightsConstants (WINDOW_DAYS).
 *
 * These are all deterministic pure functions / constants — no rendering, no
 * network. Each branch (fallbacks, lookups, empty input) is exercised.
 */
import { describe, it, expect } from 'vitest';
import { avatarColor, initials } from '@/lib/avatarUtils';
import { capabilityLabelVi, CAPABILITY_LABEL_VI } from '@/lib/capabilityLabels';
import { workflowDisplayNameVi, WORKFLOW_DISPLAY_NAME_VI } from '@/lib/workflowLabels';
import { canWrite, WRITE_ROLES } from '@/lib/permissions';
import { WINDOW_DAYS } from '@/lib/insightsConstants';

describe('avatarUtils — avatarColor', () => {
  it('produces a valid hsl() string', () => {
    expect(avatarColor('An Quang')).toMatch(/^hsl\(\d{1,3}, 55%, 65%\)$/);
  });

  it('is deterministic — same name → same colour', () => {
    expect(avatarColor('An Lan')).toBe(avatarColor('An Lan'));
  });

  it('produces a hue within 0..359', () => {
    for (const name of ['', 'a', 'Transform', 'An Fetch CQT', 'Đối soát Ví']) {
      const m = avatarColor(name).match(/^hsl\((\d{1,3}),/);
      expect(m).not.toBeNull();
      const hue = Number(m![1]);
      expect(hue).toBeGreaterThanOrEqual(0);
      expect(hue).toBeLessThan(360);
    }
  });

  it('different names usually map to different hues', () => {
    expect(avatarColor('An Quang')).not.toBe(avatarColor('An Lan'));
  });

  it('handles the empty string (hash 0 → hue 0)', () => {
    expect(avatarColor('')).toBe('hsl(0, 55%, 65%)');
  });
});

describe('avatarUtils — initials', () => {
  it('takes the first letter of the first two words when there are >= 2', () => {
    expect(initials('An Fetch CQT')).toBe('AF');
    expect(initials('Fetch Tax')).toBe('FT');
  });

  it('uses the first two characters of a single-word name', () => {
    expect(initials('Transform')).toBe('TR');
    expect(initials('x')).toBe('X');
  });

  it('splits on underscores and hyphens too', () => {
    expect(initials('fetch_tax')).toBe('FT');
    expect(initials('map-columns')).toBe('MC');
  });

  it('uppercases the result', () => {
    expect(initials('an quang')).toBe('AQ');
  });
});

describe('capabilityLabels — capabilityLabelVi', () => {
  it('returns "" for falsy input', () => {
    expect(capabilityLabelVi(undefined)).toBe('');
    expect(capabilityLabelVi(null)).toBe('');
    expect(capabilityLabelVi('')).toBe('');
  });

  it('returns the Vietnamese label for a known capability', () => {
    expect(capabilityLabelVi('fetch.cqt')).toBe('Đọc tờ khai CQT');
    expect(capabilityLabelVi('reconcile.bi_cqt')).toBe('Đối soát BI vs CQT');
  });

  it('echoes the capability id back when unknown', () => {
    expect(capabilityLabelVi('some.unknown.cap')).toBe('some.unknown.cap');
  });

  it('every entry in the map resolves to its own label', () => {
    for (const [cap, label] of Object.entries(CAPABILITY_LABEL_VI)) {
      expect(capabilityLabelVi(cap)).toBe(label);
    }
  });
});

describe('workflowLabels — workflowDisplayNameVi', () => {
  it('returns the em-dash sentinel (or fallback) for falsy id', () => {
    expect(workflowDisplayNameVi(undefined)).toBe('—');
    expect(workflowDisplayNameVi(null)).toBe('—');
    expect(workflowDisplayNameVi('', 'My Fallback')).toBe('My Fallback');
  });

  it('returns the mapped name for a known workflow id', () => {
    expect(workflowDisplayNameVi('finance.tax_reconciliation.v2')).toBe('Đối soát thuế CQT vs BI');
    expect(workflowDisplayNameVi('finance.bank_reconciliation')).toBe('Đối soát ngân hàng');
  });

  it('prefers the explicit fallback over the raw id when unknown', () => {
    expect(workflowDisplayNameVi('unknown.wf', 'Friendly Name')).toBe('Friendly Name');
  });

  it('falls back to the raw id when unknown and no fallback supplied', () => {
    expect(workflowDisplayNameVi('unknown.wf')).toBe('unknown.wf');
  });

  it('every map entry resolves to its own label', () => {
    for (const [id, name] of Object.entries(WORKFLOW_DISPLAY_NAME_VI)) {
      expect(workflowDisplayNameVi(id)).toBe(name);
    }
  });
});

describe('permissions — canWrite', () => {
  it('exposes the expected WRITE_ROLES', () => {
    expect(WRITE_ROLES).toContain('finance.tax_lead');
    expect(WRITE_ROLES).toContain('platform.admin');
  });

  it('returns false for null / undefined / empty role lists', () => {
    expect(canWrite(undefined)).toBe(false);
    expect(canWrite(null)).toBe(false);
    expect(canWrite([])).toBe(false);
  });

  it('returns true when at least one role is a write role', () => {
    expect(canWrite(['finance.tax_lead'])).toBe(true);
    expect(canWrite(['viewer', 'platform.admin'])).toBe(true);
  });

  it('returns false when no role is a write role', () => {
    expect(canWrite(['viewer', 'finance.analyst'])).toBe(false);
  });
});

describe('insightsConstants — WINDOW_DAYS', () => {
  it('offers the 7/30/90-day trailing presets', () => {
    expect(WINDOW_DAYS).toEqual([7, 30, 90]);
  });
});
