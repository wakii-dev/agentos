/**
 * Domain Pack SDK (TypeScript) — validators.
 */
import type { DomainPack, StepKind } from "./core";

export interface ValidationError {
  field: string;
  message: string;
}

const VALID_STEP_KINDS: StepKind[] = [
  "transform", "fetch", "approval", "notify",
  "mapping", "reconcile", "rules", "report", "action",
];

export function validatePack(pack: DomainPack): ValidationError[] {
  const errors: ValidationError[] = [];

  if (!pack.name?.trim()) {
    errors.push({ field: "name", message: "name is required" });
  }
  if (!pack.version) {
    errors.push({ field: "version", message: "version is required" });
  }
  if (!pack.vertical) {
    errors.push({ field: "vertical", message: "vertical is required" });
  }

  // RBAC role uniqueness
  if (new Set(pack.rbac_roles).size !== pack.rbac_roles.length) {
    errors.push({ field: "rbac_roles", message: "duplicate roles found" });
  }

  // Template node type validation
  for (let i = 0; i < pack.templates.length; i++) {
    const tmpl = pack.templates[i];
    if (!tmpl.nodes || !tmpl.edges) {
      errors.push({ field: `templates[${i}]`, message: "missing nodes or edges" });
      continue;
    }
    for (const node of tmpl.nodes) {
      const kind = node.type || node.data?.stepType;
      if (kind && !VALID_STEP_KINDS.includes(kind)) {
        errors.push({ field: `templates[${i}]`, message: `invalid step kind '${kind}'` });
      }
    }
  }

  // Redactor check
  if (pack.redactor && !pack.redactor.patterns && !pack.redactor.entity_types) {
    errors.push({ field: "redactor", message: "must have 'patterns' or 'entity_types'" });
  }

  return errors;
}
