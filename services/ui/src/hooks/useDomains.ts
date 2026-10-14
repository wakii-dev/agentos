import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api';
import type { DomainMeta } from '@/types/api';

/**
 * Shared hook for the DB-backed domain catalog (config-sot P1 — Domain SoT).
 *
 * Wraps `GET /domains` (active domains, any authenticated caller) in react-query
 * so any consumer can read the source-of-truth domain/vertical enum instead of a
 * hardcoded list. Future consumers: Templates dept/domain map (#1), BrandAvatar
 * (#2) — see P5.
 */
export function useDomains() {
  const query = useQuery<DomainMeta[]>({
    queryKey: ['domains'],
    queryFn: () => api.listDomains(),
    staleTime: 5 * 60_000, // catalog rarely changes; cache for 5 min
  });

  const domains = query.data ?? [];

  // De-duplicated, sorted list of verticals present in the catalog. Drives the
  // marketplace vertical filter (callers prepend an "all" option themselves).
  const verticals = Array.from(
    new Set(domains.map((d) => d.vertical).filter((v): v is string => !!v)),
  ).sort();

  return { ...query, domains, verticals };
}
