/**
 * RunNew session preflight (MR !394 Package 2A.3 split).
 *
 * Reads the live sessions plus the /portal-catalog entity set (DB SoT), expands the
 * workflow's declared `required_sessions` into per-entity prerequisites and reports
 * per-row readiness. Query options, the catalog-ready guard and the readiness
 * predicate are the verbatim pre-split ones, so a generic (session-less) workflow is
 * still unblocked and a gated one still waits for a resolved, non-empty prerequisite
 * set. No probe/outcome semantics live here — those remain Stage 13 (Package 2B).
 */
import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { qk } from "@/lib/queryKeys"; // TD-0067: shared query-key SoT
import { type RequiredSession, type SessionRow, type WorkflowDef } from "./runNewTypes";
import { buildActiveRequiredSessions, computeSessionStatus } from "./runNewDerivations";

export function useRunNewSessionGate(
  requiresSessions: boolean,
  wf: WorkflowDef | undefined,
  liveMode: boolean,
) {
  const sessionsQuery = useQuery<SessionRow[]>({
    queryKey: qk.sessions(),
    queryFn: () => api.listSessions(),
    enabled: liveMode,
    refetchInterval: 30_000,
  });

  // /portal-catalog (DB SoT) — the per-source_system entity set (e.g. CQT →
  // HNI/HCM/DAG) used to expand `required_sessions` into per-entity prerequisites.
  const portalCatalogQuery = useQuery({
    queryKey: qk.portalCatalog(),
    queryFn: () => api.portalCatalog(),
    staleTime: 5 * 60_000,
  });

  // The per-entity session prerequisites THIS workflow needs, built from the
  // workflow's declared `required_sessions` (source_system granularity) × the
  // /portal-catalog entity set for each source_system (DB SoT). A source_system
  // with entities (e.g. cqt_portal → HNI/HCM/DAG) expands to one prerequisite per
  // entity; one with none (bi_report/einvoice) is a single entity-less prerequisite.
  // A flow declaring only a subset gates on JUST that subset — never demanding a
  // login it won't use. Empty until the catalog resolves (see `catalogReady`).
  const activeRequiredSessions = useMemo<RequiredSession[]>(
    () => buildActiveRequiredSessions(requiresSessions, wf, portalCatalogQuery.data),
    [requiresSessions, wf, portalCatalogQuery.data],
  );

  const sessionStatus = useMemo(
    () => computeSessionStatus(sessionsQuery.data, activeRequiredSessions),
    [sessionsQuery.data, activeRequiredSessions],
  );

  // Generic workflows declare no required sessions → there is nothing to gate on,
  // so the run is always allowed. Only the session-gated (tax) flow checks readiness.
  // For the gated flow we must also wait for /portal-catalog: until it resolves
  // `activeRequiredSessions` is empty, and an empty list would make `.every()`
  // vacuously true — so require a resolved, non-empty prerequisite set as well.
  const catalogReady = !requiresSessions || portalCatalogQuery.isSuccess;
  const allSessionsReady = !requiresSessions
    || (catalogReady && sessionStatus.length > 0 && sessionStatus.every((s) => s.ready));

  return { sessionStatus, allSessionsReady };
}
