/**
 * Trang `/admin/reference-tables` — "Bảng tra cứu" (factory S1e TD-1976): masterdata mà gói
 * nhân viên số gieo (PL → nhóm phụ trách, use case → quy trình, kết luận → mã PL + Label), xem
 * và sửa theo phiên bản. Quyền `admin_flags.manage` (khớp `routes_admin_pack_tables._PERM`);
 * vị trí IA: một màn của khu Quản trị hệ thống (`ADMIN_SECTIONS`), không thêm mục sidebar.
 */
import { AdminPage } from "@/components/admin/AdminPage";
import { PackTablesPanel } from "@/components/admin/PackTablesPanel";

export function AdminReferenceTablesPage() {
  return (
    <AdminPage
      title="Bảng tra cứu"
      desc="Dữ liệu tham chiếu mà nhân viên số tra khi làm việc (PL → nhóm phụ trách, use case → quy trình, kết luận → mã PL và Label). Mỗi lần lưu là một phiên bản mới, có ghi kiểm toán; quy trình đang chạy giữ dữ liệu cũ cho tới khi được phát hành lại."
      capability="admin_flags.manage"
    >
      <PackTablesPanel />
    </AdminPage>
  );
}
