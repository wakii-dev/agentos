/**
 * Hàm thuần cho sơ đồ tổ chức — tách khỏi component để test được không cần DOM.
 *
 * Cây đến từ `GET /workforce/org-chart` (`services/api/routes_org_chart.py::_assemble`):
 * mỗi bộ phận có `job_roles[]` (kèm `workers[]` của đúng chức danh đó), `workers[]`
 * của cả bộ phận, và `children[]` đệ quy.
 */
import type { OrgChartJobRole, OrgChartWorker, OrgUnitNode } from "@/lib/workforceApi";

function hit(query: string, ...fields: (string | null | undefined)[]): boolean {
  if (!query) return true;
  const needle = query.toLowerCase();
  return fields.some((f) => (f ?? "").toLowerCase().includes(needle));
}

function filterWorkers(workers: OrgChartWorker[], query: string): OrgChartWorker[] {
  if (!query) return workers;
  return workers.filter((w) => hit(query, w.display_name, w.worker_id));
}

function filterRoles(roles: OrgChartJobRole[], query: string, unitHit: boolean): OrgChartJobRole[] {
  if (!query) return roles;
  return roles
    .map((r) => {
      const roleHit = hit(query, r.name, r.job_role_id) || r.default_skill_types.some((s) => hit(query, s));
      // Chức danh (hoặc chính bộ phận) khớp ⇒ giữ nguyên nhân sự của nó;
      // ngược lại chỉ giữ những nhân viên số khớp.
      const workers = roleHit || unitHit ? r.workers : filterWorkers(r.workers, query);
      return { ...r, workers, _keep: roleHit || workers.length > 0 } as OrgChartJobRole & { _keep: boolean };
    })
    .filter((r) => r._keep)
    .map(({ _keep: _drop, ...r }) => r);
}

/**
 * Lọc cây theo chuỗi tìm. Giữ một bộ phận khi: chính nó khớp, hoặc có chức danh /
 * nhân viên số / bộ phận con khớp. Bộ phận khớp thì KHÔNG cắt nhân sự bên trong
 * (người dùng tìm "Kế toán" muốn thấy cả phòng), còn lại chỉ giữ phần khớp.
 */
export function filterOrgTree(nodes: OrgUnitNode[], query: string): OrgUnitNode[] {
  const q = query.trim();
  if (!q) return nodes;
  const out: OrgUnitNode[] = [];
  for (const node of nodes) {
    const unitHit = hit(q, node.name, node.slug);
    const children = filterOrgTree(node.children, q);
    const jobRoles = filterRoles(node.job_roles, q, unitHit);
    const workers = unitHit ? node.workers : filterWorkers(node.workers, q);
    if (unitHit || children.length > 0 || jobRoles.length > 0 || workers.length > 0) {
      out.push({ ...node, children, job_roles: jobRoles, workers });
    }
  }
  return out;
}

/** Tổng số nhân viên số còn lại sau khi lọc (backend `worker_count` là số CHƯA lọc). */
export function countVisibleWorkers(nodes: OrgUnitNode[]): number {
  return nodes.reduce((acc, n) => acc + n.workers.length + countVisibleWorkers(n.children), 0);
}

/**
 * `default_skill_types` của một chức danh — NGUỒN CHUẨN của "kỹ năng" một nhân
 * viên số phụ trách (ADR-0058 §6). Trả `null` khi không tìm thấy chức danh trong
 * cây (đã bị xoá / ngoài phạm vi xem) để màn gọi nói rõ thiếu, không im lặng
 * hiện "không có kỹ năng".
 */
export function findJobRoleSkillTypes(nodes: OrgUnitNode[], jobRoleId: string | null | undefined): string[] | null {
  if (!jobRoleId) return null;
  for (const node of nodes) {
    for (const role of node.job_roles) {
      if (role.job_role_id === jobRoleId) return role.default_skill_types;
    }
    const nested = findJobRoleSkillTypes(node.children, jobRoleId);
    if (nested !== null) return nested;
  }
  return null;
}
