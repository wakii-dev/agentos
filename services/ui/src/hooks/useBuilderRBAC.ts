import { api } from "@/lib/api";

export interface BuilderPermissions {
  canEdit: boolean;
  canPublish: boolean;
  canValidate: boolean;
  roles: string[];
}

/**
 * RBAC hook for Builder page.
 * - builder.finance / builder.tax can edit own department templates
 * - platform.admin can edit all + approve publish
 * - workflow.publish role required to publish
 *
 * All role strings here MUST match `services/api/auth.py::VALID_ROLES` exactly
 * (ADR-0006 §Decision item 2 — "No FE-only roles"). The legacy role string
 * (reverse-ordered form) was renamed to `platform.admin` in Wave 3
 * (Stream C, see `docs/plans/rbac-sse-gap-closure-plan.html` §2.4 and
 * ADR-0006 §Gap closure 2026-05-20).
 */
export function useBuilderRBAC(templateDepartment?: string): BuilderPermissions {
  const user = api.user();
  const roles = user?.roles ?? [];

  const isAdmin = roles.includes("platform.admin");
  const hasDeptRole = templateDepartment ? roles.some((r) => r === `builder.${templateDepartment}`) : false;
  const canEdit = isAdmin || hasDeptRole;
  const canPublish = isAdmin || roles.includes("workflow.publish");
  const canValidate = canEdit;

  return { canEdit, canPublish, canValidate, roles };
}
