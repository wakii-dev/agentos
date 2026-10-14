/**
 * Query-key single source of truth (TD-0067 · pairs with TD-0080).
 *
 * TanStack Query matches keys by STRUCTURAL equality, so two call-sites that each
 * write the literal `['sessions']` are "correct today" yet silently desync the moment
 * one side changes shape (e.g. adds a tenant scope or a typed-probe segment). Declaring
 * every shared key here exactly ONCE removes that class of drift: producers import `qk`
 * and never re-type the literal.
 *
 * Each accessor returns a fresh `readonly` tuple (structurally identical to the literal
 * it replaces) so callers keep the existing "new array each render" semantics TanStack
 * already de-dupes — i.e. this is a pure rename, no behavior change.
 */
export const qk = {
  /** The live session list — `GET /sessions`, polled @30s. */
  sessions: () => ['sessions'] as const,
  /** The source-system catalog — `GET /portal-catalog` (DB SoT). */
  portalCatalog: () => ['portal-catalog'] as const,
  /** Tenant-scoped accounting dataset metadata — `GET /v1/datasets/catalog`. */
  datasetCatalog: () => ['dataset-catalog'] as const,
} as const;
