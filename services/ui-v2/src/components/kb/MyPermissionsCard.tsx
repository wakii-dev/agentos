/**
 * "Quyền của tôi" — CHỈ ĐỌC (ADR-0097, spec kb-doc-faq-lifecycle D-5 sửa, R-4, D-15).
 *
 * AgentOS không giữ dữ liệu phân quyền: cấp (Nhân viên soạn / Trưởng bộ phận) theo từng
 * phòng ban đến từ hệ thống định danh (nhóm `kb/<phòng-ban>/<cấp>`, hoặc vai chung × claim
 * `departments`). Thẻ này chỉ cho người dùng thấy server đọc được gì từ token của họ
 * (`GET /kb/me/permissions`) và câu hướng dẫn `notice` của server — không có gì sửa được
 * ở đây; muốn đổi quyền thì nhờ quản trị SSO/IAM/Keycloak, rồi đăng nhập lại.
 */
import { useQuery } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { KB_LEVEL_LABELS } from "@/lib/kbFaqLabels";
import type { KbMyPermissions } from "@/lib/kbLifecycleTypes";
import { Badge } from "@/components/ui";

const SOURCE_LABELS: Record<KbMyPermissions["source"], string> = {
  groups: "Nhóm quyền KB trong hệ thống định danh",
  roles_departments: "Vai KB chung × phòng ban trong tài khoản",
  none: "Chưa có quyền KB nào",
};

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
        <h3 id="kb-my-permissions-title" className="text-sm font-semibold text-ink">Quyền của tôi</h3>
        {data && <span className="text-xs text-muted">· {SOURCE_LABELS[data.source] ?? data.source}</span>}
        {data?.admin_read_only && (
          <Badge className="bg-status-info-bg text-status-info">Quản trị: chỉ xem + cấu hình</Badge>
        )}
      </div>
      {me.isLoading && <p className="text-xs text-muted">Đang đọc quyền của bạn…</p>}
      {me.isError && (
        <p className="text-xs text-status-err" role="alert">
          Không đọc được quyền của bạn — các nút thao tác vẫn theo quyết định của máy chủ.
        </p>
      )}
      {data && (
        <>
          {data.departments.length > 0 ? (
            <ul className="flex flex-wrap gap-2" aria-label="Cấp theo phòng ban">
              {data.departments.map((d) => (
                <li key={`${d.department}:${d.level}`}
                  className="rounded-full bg-card-2 px-3 py-1 text-xs text-ink">
                  <span className="font-mono">{d.department}</span>
                  {" · "}{KB_LEVEL_LABELS[d.level] ?? d.level}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-muted">Bạn chưa là Nhân viên soạn hay Trưởng bộ phận của phòng ban nào.</p>
          )}
          {data.notice && <p className="text-xs text-muted">{data.notice}</p>}
        </>
      )}
    </section>
  );
}
