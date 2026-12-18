/**
 * Trang `/department-staff` — "Nhân sự của phòng" (spec cross-tenant-staff R-2 · R-3 · R-4 · R-12,
 * ADR-0106).
 *
 * Lead đơn vị gốc thấy nhân sự thuộc phòng mình (cùng đơn vị gốc, có vai trò `<phòng>.*`; quản
 * trị nền tảng thấy toàn đơn vị gốc), kèm các đơn vị họ đang được làm việc; cấp thêm một đơn vị
 * (hiệu lực ngay, không hạn, đơn vị đích không cần duyệt) hoặc gỡ (hiệu lực ngay, có xác nhận).
 * Người được cấp/gỡ nhận tin FPT Chat; gửi lỗi không chặn việc cấp/gỡ — trang báo lại.
 *
 * IA: nhóm nav ngay sau "Nhân viên số", capability `people.cross_tenant.manage` (chỉ lớp hiển
 * thị; backend vẫn chặn). Người dùng tới từ sidebar, hoặc từ câu lỗi "nhờ lead đơn vị gốc cấp
 * quyền tại Nhân sự của phòng" mà quy trình báo cho nhân viên.
 */
import { PageFrame } from "@/components/PageFrame";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { AdminTable, SavedNote } from "@/components/admin/adminUi";
import { RevokeGrantDialog } from "@/components/people/RevokeGrantDialog";
import { StaffRow } from "@/components/people/StaffRow";
import {
  peopleApi, peopleErrorMessage, peopleKeys, type CrossTenantGrant, type CrossTenantNotification,
  type DepartmentStaffPerson,
} from "@/lib/peopleApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "admin.people.page.title", defaultMessage: "Nhân sự của phòng", description: "Tiêu đề trang Nhân sự của phòng" },
  desc: { id: "admin.people.page.desc", defaultMessage: "Cấp cho nhân sự của phòng quyền làm việc ở đơn vị khác. Quy trình của đơn vị đó sẽ dùng mã truy cập và phiên đăng nhập của họ ở đơn vị gốc; mọi lượt dùng đều ghi nhật ký. Gỡ quyền có hiệu lực ngay.", description: "Mô tả trang Nhân sự của phòng" },
  depts: { id: "admin.people.page.depts", defaultMessage: "Phòng đang quản lý: {depts} · đơn vị gốc {home}", description: "Dòng đầu trang; {depts} danh sách phòng, {home} đơn vị gốc" },
  deptsAdmin: { id: "admin.people.page.depts-admin", defaultMessage: "Quản trị nền tảng: toàn bộ nhân sự đơn vị gốc {home}", description: "Dòng đầu trang cho quản trị; {home} đơn vị gốc" },
  loading: { id: "admin.people.page.loading", defaultMessage: "Đang tải nhân sự của phòng…", description: "Spinner khi tải" },
  loadError: { id: "admin.people.page.load-error", defaultMessage: "Không tải được nhân sự của phòng.", description: "Lỗi tải trang" },
  emptyTitle: { id: "admin.people.page.empty-title", defaultMessage: "Phòng chưa có nhân sự nào trong danh bạ", description: "Trạng thái rỗng" },
  emptyHint: { id: "admin.people.page.empty-hint", defaultMessage: "Nhân sự xuất hiện ở đây khi có vai trò thuộc phòng anh/chị trong danh bạ công ty.", description: "Gợi ý trạng thái rỗng" },
  caption: { id: "admin.people.page.caption", defaultMessage: "Nhân sự của phòng và các đơn vị được làm việc", description: "Mô tả bảng cho trình đọc màn hình" },
  colPerson: { id: "admin.people.page.col-person", defaultMessage: "Nhân sự", description: "Cột người" },
  colRoles: { id: "admin.people.page.col-roles", defaultMessage: "Vai trò trong phòng", description: "Cột vai trò" },
  colTenants: { id: "admin.people.page.col-tenants", defaultMessage: "Đơn vị được làm việc", description: "Cột đơn vị đang được làm việc" },
  colLastUsed: { id: "admin.people.page.col-last-used", defaultMessage: "Lần dùng gần nhất", description: "Cột lần dùng gần nhất của từng quyền" },
  colGrant: { id: "admin.people.page.col-grant", defaultMessage: "Cấp thêm", description: "Cột cấp thêm đơn vị" },
  granted: { id: "admin.people.page.granted", defaultMessage: "Đã cấp cho {person} làm việc ở {unit}.", description: "Sau khi cấp; {person} người, {unit} đơn vị" },
  revoked: { id: "admin.people.page.revoked", defaultMessage: "Đã gỡ quyền làm việc ở {unit} của {person}.", description: "Sau khi gỡ; {person} người, {unit} đơn vị" },
  unchanged: { id: "admin.people.page.unchanged", defaultMessage: "Không có gì thay đổi — quyền này đã ở trạng thái đó.", description: "Cấp/gỡ lặp lại" },
  notifyFailed: { id: "admin.people.page.notify-failed", defaultMessage: "Chưa gửi được tin FPT Chat cho người này ({outcome}). Quyền vẫn đã được ghi; anh/chị có thể báo trực tiếp.", description: "Cảnh báo không chặn khi gửi tin lỗi; {outcome} mã kết quả" },
  actionError: { id: "admin.people.page.action-error", defaultMessage: "Không thực hiện được thao tác.", description: "Lỗi khi cấp/gỡ" },
});

interface Pending { person: DepartmentStaffPerson; grant: CrossTenantGrant }

export function DepartmentStaffPage() {
  const qc = useQueryClient();
  const [saved, setSaved] = useState("");
  const [warn, setWarn] = useState("");
  const [revoking, setRevoking] = useState<Pending | null>(null);
  const q = useQuery({ queryKey: peopleKeys.departmentStaff(), queryFn: () => peopleApi.departmentStaff() });

  const report = (done: string, note: CrossTenantNotification | null) => {
    setSaved(note === null ? t(MSG.unchanged) : done);
    setWarn(note && note.outcome !== "sent" ? t(MSG.notifyFailed, { outcome: note.outcome }) : "");
  };
  const grant = useMutation({
    mutationFn: ({ person, tenant }: { person: DepartmentStaffPerson; tenant: string }) =>
      peopleApi.grant(person.username, tenant),
    onSuccess: (r, v) => report(t(MSG.granted, { person: v.person.username, unit: v.tenant }), r.notification),
    onSettled: () => qc.invalidateQueries({ queryKey: peopleKeys.all }),
  });
  const revoke = useMutation({
    mutationFn: ({ grant: g, note }: Pending & { note: string }) => peopleApi.revoke(g.id, note),
    onSuccess: (r, v) => report(
      t(MSG.revoked, { person: v.person.username, unit: v.grant.target_tenant }), r.notification),
    onSettled: () => { setRevoking(null); return qc.invalidateQueries({ queryKey: peopleKeys.all }); },
  });
  const failure = grant.error ?? revoke.error;
  const busy = grant.isPending || revoke.isPending;
  const data = q.data;

  return (
    <PageFrame className="ao-rise" head={<PageHeader title={t(MSG.title)} desc={t(MSG.desc)} />}>
      <div className="flex flex-col gap-5">
        {data && (
          <p className="text-sm text-muted">
            {data.dept_keys.length
              ? t(MSG.depts, { depts: data.dept_keys.join(", "), home: data.home_tenant })
              : t(MSG.deptsAdmin, { home: data.home_tenant })}
          </p>
        )}
        <SavedNote message={saved} />
        {warn && (
          <div role="status" className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn">{warn}</div>
        )}
        {failure && <ErrorNote message={peopleErrorMessage(failure, t(MSG.actionError))} />}
        {q.isLoading && <Spinner label={t(MSG.loading)} />}
        {q.isError && <ErrorNote message={peopleErrorMessage(q.error, t(MSG.loadError))} />}
        {data && data.items.length === 0 && <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />}
        {data && data.items.length > 0 && (
          <AdminTable caption={t(MSG.caption)}
            columns={[t(MSG.colPerson), t(MSG.colRoles), t(MSG.colTenants), t(MSG.colLastUsed), t(MSG.colGrant)]}>
            {data.items.map((person) => (
              <StaffRow key={person.username} person={person} selectable={data.tenants_selectable}
                busy={busy}
                onGrant={(p, tenant) => { setSaved(""); setWarn(""); grant.reset(); revoke.reset(); grant.mutate({ person: p, tenant }); }}
                onRevoke={(p, g) => { setSaved(""); setWarn(""); grant.reset(); revoke.reset(); setRevoking({ person: p, grant: g }); }} />
            ))}
          </AdminTable>
        )}
      </div>
      {revoking && (
        <RevokeGrantDialog person={revoking.person.username} tenant={revoking.grant.target_tenant}
          pending={revoke.isPending} onClose={() => setRevoking(null)}
          onConfirm={(note) => revoke.mutate({ ...revoking, note })} />
      )}
    </PageFrame>
  );
}
