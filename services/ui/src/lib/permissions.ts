/**
 * Shared FE permission helpers (config-sot P5 — FE re-wire + dedup).
 *
 * `WRITE_ROLES` was previously hardcoded IDENTICALLY in both ValueDashboard.tsx
 * and insights/Goals.tsx. It is consolidated here as the single source so the
 * two pages can't drift. The role IDENTITIES are code-defined server-side
 * (`auth.VALID_ROLES`); this is the FE mirror of which of those roles may write
 * value/goal data. The canonical role catalog is also exposed at GET /admin/roles
 * (`api.adminListRoles()`) for admin pickers — see Users.tsx.
 */

/** Roles permitted to edit ROI assumptions / create-and-edit goals. */
export const WRITE_ROLES = ['finance.tax_lead', 'platform.admin'] as const;

/** True when any of the caller's roles is in WRITE_ROLES. */
export function canWrite(roles: readonly string[] | undefined | null): boolean {
  if (!roles) return false;
  return roles.some((r) => (WRITE_ROLES as readonly string[]).includes(r));
}
