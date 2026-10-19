/**
 * "Sơ đồ tổ chức" (`/workforce/org-chart`) — parity sơ đồ tổ chức v2.
 *
 * Khác v2 ở DỮ LIỆU, không chỉ ở giao diện: v2 dựng cây từ registry loại kỹ năng
 * ("Phòng" = category, "Tổ" = loại kỹ năng), còn v3 đọc tổ chức THẬT
 * (`org_units` → `job_roles` → `workers`) — xem docstring
 * `services/api/routes_org_chart.py`. Vì thế trang này không có khái niệm
 * "category" nữa; category chỉ còn nhóm catalog kỹ năng.
 *
 * Ô tìm lọc ở CLIENT là có chủ ý: `GET /workforce/org-chart` trả về cả cây trong
 * một lần gọi (không có tham số tìm), nên lọc tại chỗ là đúng dữ liệu đang có —
 * khác với danh sách `/workers` vốn phân trang nên phải lọc ở server.
 */
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowLeft, Search } from "lucide-react";
import { Button, EmptyState, ErrorNote, PageHeader, Spinner, TextInput } from "@/components/ui";
import { useCapability } from "@/lib/useCapability";
import { OrgUnitTree } from "@/components/workforce/OrgUnitTree";
import { countVisibleWorkers, filterOrgTree } from "@/components/workforce/orgChartModel";
import { type OrgUnitNode, workforceApi, workforceErrorMessage } from "@/lib/workforceApi";

/** Mọi id chức danh trong cây — dùng cho nút "Hiện/Ẩn nhân viên số". */
function allRoleIds(nodes: OrgUnitNode[]): string[] {
  return nodes.flatMap((n) => [...n.job_roles.map((r) => r.job_role_id), ...allRoleIds(n.children)]);
}

export function WorkforceOrgChartPage() {
  const capability = useCapability("workers.read");
  const [search, setSearch] = useState("");
  const [openIds, setOpenIds] = useState<Set<string>>(new Set());

  const chart = useQuery({
    queryKey: ["workforce", "org-chart"],
    queryFn: () => workforceApi.getOrgChart(),
    staleTime: 5 * 60 * 1000,
  });

  const nodes = useMemo(() => filterOrgTree(chart.data ?? [], search), [chart.data, search]);
  const roleIds = useMemo(() => allRoleIds(nodes), [nodes]);
  const allOpen = roleIds.length > 0 && roleIds.every((id) => openIds.has(id));

  const toggle = (id: string) =>
    setOpenIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <div className="ao-rise">
      <Link
        to="/workforce"
        className="mb-4 inline-flex items-center gap-1.5 text-sm font-semibold text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Danh sách nhân viên số
      </Link>

      <PageHeader
        title="Sơ đồ tổ chức"
        desc="Khối → Phòng → Bộ phận → Chức danh → Nhân viên số, theo đúng tổ chức của bạn. Bấm một chức danh để xem nhân viên số của chức danh đó."
        actions={
          <Button
            variant="ghost"
            onClick={() => setOpenIds(allOpen ? new Set() : new Set(roleIds))}
            disabled={roleIds.length === 0}
          >
            {allOpen ? "Ẩn nhân viên số" : "Hiện nhân viên số"}
          </Button>
        }
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message="Bạn chưa được cấp quyền xem nhân viên số (workers.read). Liên hệ quản trị nền tảng." />
        </div>
      )}

      <div className="mb-5 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="org-search" className="text-sm font-medium text-ink">Tìm trong sơ đồ</label>
          <div className="flex items-center gap-2">
            <TextInput
              id="org-search"
              className="min-w-64"
              placeholder="Tên bộ phận, chức danh hoặc nhân viên số…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Search className="h-4 w-4 text-muted" aria-hidden="true" />
          </div>
        </div>
        {search.trim() && (
          <span className="pb-2 text-xs text-muted">
            {countVisibleWorkers(nodes)} nhân viên số khớp
          </span>
        )}
      </div>

      {chart.isLoading && <Spinner label="Đang tải sơ đồ tổ chức…" />}
      {chart.isError && (
        <ErrorNote message={workforceErrorMessage(chart.error, "Không tải được sơ đồ tổ chức.")} />
      )}

      {!chart.isLoading && !chart.isError && nodes.length === 0 && (
        <EmptyState
          title={search.trim() ? "Không có kết quả khớp" : "Chưa có bộ phận nào"}
          hint={
            search.trim()
              ? "Thử từ khoá ngắn hơn, hoặc xoá ô tìm để xem toàn bộ sơ đồ."
              : "Tổ chức chưa được khai báo cho chuỗi của bạn."
          }
        />
      )}

      {nodes.length > 0 && <OrgUnitTree nodes={nodes} openIds={openIds} onToggle={toggle} />}
    </div>
  );
}
