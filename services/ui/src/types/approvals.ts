/**
 * Approval decision payload types — snake_case mirror of the backend
 * Pydantic schema (`services/api/app.py:421-453`).
 *
 * Per ADR-0002 (`docs/roadmap/decisions/0002-approval-reason-schema.md`),
 * every `POST /approvals/{id}/decide` payload MUST carry the structured
 * pair {reason_category, reason_note}. Field names are intentionally
 * snake_case for BE parity — the api layer must NOT camelCase-transform
 * them.
 */

export const REASON_CATEGORIES = [
  'compliance',
  'risk',
  'data_quality',
  'process_exception',
  'other',
] as const;

export type ReasonCategory = (typeof REASON_CATEGORIES)[number];

export interface ApprovalReason {
  reason_category: ReasonCategory;
  /** Free-text note. FE enforces length ≥ 10. */
  reason_note: string;
}

/**
 * Type guard — accepts any value, narrows to ApprovalReason when shape matches.
 * Used by offline-cache migration to distinguish new vs old persisted shapes.
 */
export function isApprovalReason(value: unknown): value is ApprovalReason {
  if (!value || typeof value !== 'object') return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.reason_category === 'string' &&
    (REASON_CATEGORIES as readonly string[]).includes(v.reason_category) &&
    typeof v.reason_note === 'string'
  );
}
