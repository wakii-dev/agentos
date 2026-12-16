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
import { PageFrame } from "@/components/PageFrame";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowLeft, Search } from "lucide-react";
import { Button, EmptyState, ErrorNote, PageHeader, Spinner, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";
import { useCapability } from "@/lib/useCapability";
import { OrgUnitTree } from "@/components/workforce/OrgUnitTree";
import { countVisibleWorkers, filterOrgTree } from "@/components/workforce/orgChartModel";
import { type OrgUnitNode, workforceApi, workforceErrorMessage } from "@/lib/workforceApi";

const MSG = defineMessages({
  back: { id: "work.org-chart.page.back", defaultMessage: "Danh sách nhân viên số", description: "Liên kết quay về danh sách nhân viên số" },
  title: { id: "work.org-chart.page.title", defaultMessage: "Sơ đồ tổ chức", description: "Tiêu đề trang sơ đồ tổ chức" },
  desc: { id: "work.org-chart.page.desc", defaultMessage: "Khối → Phòng → Bộ phận → Chức danh → Nhân viên số, theo đúng tổ chức của bạn. Bấm một chức danh để xem nhân viên số của chức danh đó.", description: "Mô tả trang sơ đồ tổ chức" },
  hideWorkers: { id: "work.org-chart.page.hide-workers", defaultMessage: "Ẩn nhân viên số", description: "Nút thu gọn mọi chức danh" },
  showWorkers: { id: "work.org-chart.page.show-workers", defaultMessage: "Hiện nhân viên số", description: "Nút mở mọi chức danh để xem nhân viên số" },
  noPermission: { id: "work.org-chart.page.no-permission", defaultMessage: "Bạn chưa được cấp quyền xem nhân viên số ({perm}). Liên hệ quản trị nền tảng.", description: "Cảnh báo thiếu quyền; {perm} = mã quyền workers.read" },
  searchLabel: { id: "work.org-chart.page.search-label", defaultMessage: "Tìm trong sơ đồ", description: "Nhãn ô tìm trong sơ đồ" },
  searchPlaceholder: { id: "work.org-chart.page.search-placeholder", defaultMessage: "Tên bộ phận, chức danh hoặc nhân viên số…", description: "Placeholder ô tìm trong sơ đồ" },
  matches: { id: "work.org-chart.page.matches", defaultMessage: "{n, plural, other {# nhân viên số khớp}}", description: "Số nhân viên số khớp ô tìm" },
  loading: { id: "work.org-chart.page.loading", defaultMessage: "Đang tải sơ đồ tổ chức…", description: "Spinner khi tải sơ đồ" },
  loadError: { id: "work.org-chart.page.load-error", defaultMessage: "Không tải được sơ đồ tổ chức.", description: "Lỗi tải sơ đồ" },
  noMatch: { id: "work.org-chart.page.no-match", defaultMessage: "Không có kết quả khớp", description: "Tiêu đề khi tìm không ra" },
  noUnits: { id: "work.org-chart.page.no-units", defaultMessage: "Chưa có bộ phận nào", description: "Tiêu đề khi chưa có bộ phận" },
  noMatchHint: { id: "work.org-chart.page.no-match-hint", defaultMessage: "Thử từ khoá ngắn hơn, hoặc xoá ô tìm để xem toàn bộ sơ đồ.", description: "Gợi ý khi tìm không ra" },
  noUnitsHint: { id: "work.org-chart.page.no-units-hint", defaultMessage: "Tổ chức chưa được khai báo cho chuỗi của bạn.", description: "Gợi ý khi chưa khai báo tổ chức cho chuỗi (pháp nhân)" },
});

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

  // Tên loại kỹ năng cho chip của chức danh; lỗi tải ⇒ map rỗng (chip dùng lại mã) thay vì ẩn.
  const catalog = useQuery({
    queryKey: ["skill-types"],
    queryFn: () => workforceApi.listSkillTypes(),
    staleTime: 5 * 60 * 1000,
  });
  const skillNames = useMemo(() => {
    if (catalog.isLoading) return null;
    return new Map((catalog.data ?? []).map((st) => [st.type_id, st.display_name] as const));
  }, [catalog.isLoading, catalog.data]);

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
    <PageFrame className="ao-rise" head={(
      <>
      <Link
        to="/workforce"
        className="mb-4 inline-flex items-center gap-1.5 text-sm font-semibold text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" /> {t(MSG.back)}
      </Link>

      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
        actions={
          <Button
            variant="ghost"
            onClick={() => setOpenIds(allOpen ? new Set() : new Set(roleIds))}
            disabled={roleIds.length === 0}
          >
            {allOpen ? t(MSG.hideWorkers) : t(MSG.showWorkers)}
          </Button>
        }
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message={t(MSG.noPermission, { perm: "workers.read" })} />
        </div>
      )}

      <div className="mb-5 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="org-search" className="text-sm font-medium text-ink">{t(MSG.searchLabel)}</label>
          <div className="flex items-center gap-2">
            <TextInput
              id="org-search"
              className="min-w-64"
              placeholder={t(MSG.searchPlaceholder)}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Search className="h-4 w-4 text-muted" aria-hidden="true" />
          </div>
        </div>
        {search.trim() && (
          <span className="pb-2 text-xs text-muted">
            {t(MSG.matches, { n: countVisibleWorkers(nodes) })}
          </span>
        )}
      </div>
      </>
    )}>
      {chart.isLoading && <Spinner label={t(MSG.loading)} />}
      {chart.isError && (
        <ErrorNote message={workforceErrorMessage(chart.error, t(MSG.loadError))} />
      )}

      {!chart.isLoading && !chart.isError && nodes.length === 0 && (
        <EmptyState
          title={search.trim() ? t(MSG.noMatch) : t(MSG.noUnits)}
          hint={
            search.trim()
              ? t(MSG.noMatchHint)
              : t(MSG.noUnitsHint)
          }
        />
      )}

      {nodes.length > 0 && <OrgUnitTree nodes={nodes} openIds={openIds} onToggle={toggle} skillNames={skillNames} />}
    </PageFrame>
  );
}
