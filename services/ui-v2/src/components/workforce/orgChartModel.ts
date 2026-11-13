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

// ── Lựa chọn cho biểu mẫu tạo nhân viên số (R-3) ────────────────────────────

/** Một bộ phận CHỌN ĐƯỢC, kèm đường dẫn tổ tiên để người dùng không lẫn tên trùng. */
export interface OrgUnitOption {
  org_unit_id: string;
  /** Tên bộ phận. */
  name: string;
  /** "Khối Tài chính › Phòng Kế toán" — đủ ngữ cảnh khi hai phòng trùng tên. */
  label: string;
  job_roles: OrgChartJobRole[];
}

/**
 * Làm phẳng cây thành danh sách bộ phận chọn được.
 *
 * Bỏ node `org_unit_id === null`: đó là rổ "Chưa thuộc bộ phận" do backend dựng
 * (`routes_org_chart._orphans`), không phải một bộ phận thật — gán nhân viên số
 * vào đó sẽ là 422 `unknown org_unit_id`. Muốn "chưa thuộc bộ phận" thì KHÔNG gửi
 * `org_unit_id`, chứ không chọn rổ này.
 */
export function flattenOrgUnitOptions(nodes: OrgUnitNode[], trail: string[] = []): OrgUnitOption[] {
  const out: OrgUnitOption[] = [];
  for (const node of nodes) {
    const path = [...trail, node.name];
    if (node.org_unit_id) {
      out.push({
        org_unit_id: node.org_unit_id,
        name: node.name,
        label: path.join(" › "),
        job_roles: node.job_roles,
      });
    }
    out.push(...flattenOrgUnitOptions(node.children, path));
  }
  return out;
}

/**
 * Chức danh chọn được: của ĐÚNG bộ phận đang chọn, hoặc toàn bộ cây khi chưa chọn
 * bộ phận (backend cho phép gán chức danh mà chưa gán bộ phận). Lọc trùng theo
 * `job_role_id` vì một chức danh có thể xuất hiện ở nhiều nhánh.
 */
export function jobRoleOptions(
  nodes: OrgUnitNode[], orgUnitId: string | null | undefined,
): OrgChartJobRole[] {
  const units = flattenOrgUnitOptions(nodes);
  const pool = orgUnitId
    ? (units.find((u) => u.org_unit_id === orgUnitId)?.job_roles ?? [])
    : units.flatMap((u) => u.job_roles);
  const seen = new Set<string>();
  return pool.filter((r) => {
    if (seen.has(r.job_role_id)) return false;
    seen.add(r.job_role_id);
    return true;
  });
}
