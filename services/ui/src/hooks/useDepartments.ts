import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api';
import type { Department } from '@/types/api';

/**
 * Shared hook for the DB-backed department catalog (sot-closeout A1 — Department SoT).
 *
 * Wraps `GET /departments` (enabled departments, any authenticated caller) in
 * react-query so any consumer reads the source-of-truth department list instead of
 * a hardcoded array. Each row carries `domain` (the vertical link) + `domain_filters`
 * (the curated substring grouping) so the FE maps dept → domain from the DB rather
 * than a substring heuristic.
 *
 * Consumers: TeamCreation activate-form dept multiselect (#1), Templates dept tabs
 * + dept→domain filter (#1).
 */
export function useDepartments() {
  const query = useQuery<Department[]>({
    queryKey: ['departments'],
    queryFn: () => api.listDepartments(),
    staleTime: 5 * 60_000, // catalog rarely changes; cache for 5 min
  });

  // Sorted by display_order then name so the picker order is stable + admin-driven.
  const departments = (query.data ?? [])
    .slice()
    .sort(
      (a, b) =>
        (a.display_order ?? 100) - (b.display_order ?? 100) ||
        a.name.localeCompare(b.name),
    );

  return { ...query, departments };
}
