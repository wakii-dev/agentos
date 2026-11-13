/**
 * "Quyền của tôi" — CHỈ ĐỌC (ADR-0097, spec kb-doc-faq-lifecycle D-5 sửa, R-4, D-15).
 *
 * AgentOS không giữ dữ liệu phân quyền: cấp (Nhân viên soạn / Trưởng bộ phận) theo từng
 * phòng ban đến từ hệ thống định danh (nhóm `kb/<phòng-ban>/<cấp>`, hoặc vai chung × claim
 * `departments`). Thẻ này chỉ cho người dùng thấy server đọc được gì từ token của họ
 * (`GET /kb/me/permissions`) kèm câu hướng dẫn do FE tự dịch (`notice` của server là chuỗi
 * tiếng Việt cố định nên không in ra — #1673) — không có gì sửa được ở đây; muốn đổi quyền thì nhờ quản trị SSO/IAM/Keycloak, rồi đăng nhập lại.
 */
import { useQuery } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { KB_LEVEL_LABELS } from "@/lib/kbFaqLabels";
import type { KbMyPermissions } from "@/lib/kbLifecycleTypes";
import { Badge } from "@/components/ui";
import { translatedTable } from "@/lib/kbI18n";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  sourceGroups: { id: "kb.my-permissions-card.source-groups", defaultMessage: "Nhóm quyền KB trong hệ thống định danh", description: "Nguồn quyền KB `groups`" },
  sourceRolesDepartments: { id: "kb.my-permissions-card.source-roles-departments", defaultMessage: "Vai KB chung × phòng ban trong tài khoản", description: "Nguồn quyền KB `roles_departments`" },
  sourceNone: { id: "kb.my-permissions-card.source-none", defaultMessage: "Chưa có quyền KB nào", description: "Nguồn quyền KB `none`" },
  title: { id: "kb.my-permissions-card.title", defaultMessage: "Quyền của tôi", description: "Tiêu đề thẻ" },
  adminRo: { id: "kb.my-permissions-card.admin-ro", defaultMessage: "Quản trị: chỉ xem + cấu hình", description: "Badge" },
  loading: { id: "kb.my-permissions-card.loading", defaultMessage: "Đang đọc quyền của bạn…", description: "Đang tải" },
  loadError: { id: "kb.my-permissions-card.load-error", defaultMessage: "Không đọc được quyền của bạn — các nút thao tác vẫn theo quyết định của máy chủ.", description: "Lỗi đọc quyền" },
  byDept: { id: "kb.my-permissions-card.by-dept", defaultMessage: "Cấp theo phòng ban", description: "aria-label" },
  notice: { id: "kb.my-permissions-card.notice", defaultMessage: "Quyền Nhân viên soạn / Trưởng bộ phận do SSO/IAM cấp cho tài khoản của anh chị. Muốn thay đổi, liên hệ quản trị định danh (SSO/IAM).", description: "Ghi chú: quyền KB không quản lý trong AgentOS (thay cho `notice` tiếng Việt cố định của máy chủ)" },
  noLevel: { id: "kb.my-permissions-card.no-level", defaultMessage: "Bạn chưa là Nhân viên soạn hay Trưởng bộ phận của phòng ban nào.", description: "Không có cấp" },
});

const SOURCE_LABELS: Record<KbMyPermissions["source"], string> = translatedTable({
  groups: MSG.sourceGroups,
  roles_departments: MSG.sourceRolesDepartments,
  none: MSG.sourceNone,
});

export function MyPermissionsCard() {
  const me = useQuery({
    queryKey: ["kb", "me", "permissions"],
    queryFn: () => kbLifecycleApi.myPermissions(),
    staleTime: 5 * 60_000,
  });
  const data = me.data;

  return (
    <section aria-labelledby="kb-my-permissions-title" data-testid="kb-my-permissions"
      className="flex flex-col gap-2 rounded-2xl border border-line bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="kb-my-permissions-title" className="text-sm font-semibold text-ink">{t(MSG.title)}</h3>
        {data && <span className="text-xs text-muted">· {SOURCE_LABELS[data.source] ?? data.source}</span>}
        {data?.admin_read_only && (
          <Badge className="bg-status-info-bg text-status-info">{t(MSG.adminRo)}</Badge>
        )}
      </div>
      {me.isLoading && <p className="text-xs text-muted">{t(MSG.loading)}</p>}
      {me.isError && (
        <p className="text-xs text-status-err" role="alert">
          {t(MSG.loadError)}
        </p>
      )}
      {data && (
        <>
          {data.departments.length > 0 ? (
            <ul className="flex flex-wrap gap-2" aria-label={t(MSG.byDept)}>
              {data.departments.map((d) => (
                <li key={`${d.department}:${d.level}`}
                  className="rounded-full bg-card-2 px-3 py-1 text-xs text-ink">
                  <span className="font-mono">{d.department}</span>
                  {" · "}{KB_LEVEL_LABELS[d.level] ?? d.level}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-muted">{t(MSG.noLevel)}</p>
          )}
          <p className="text-xs text-muted">{t(MSG.notice)}</p>
        </>
      )}
    </section>
  );
}
