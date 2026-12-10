/**
 * Trang `/admin/reference-tables` — "Bảng tra cứu" (factory S1e TD-1976): masterdata mà gói
 * nhân viên số gieo (PL → nhóm phụ trách, use case → quy trình, kết luận → mã PL + Label), xem
 * và sửa theo phiên bản. Vào từ tab Quản trị hệ thống hoặc lối tắt cùng tên trong Cài đặt.
 */
import { AdminPage, ADMIN_SECTION_MESSAGES } from "@/components/admin/AdminPage";
import { defineMessages, t } from "@/lib/i18n";
import { PackTablesPanel } from "@/components/admin/PackTablesPanel";
import { PACK_TABLE_EDIT_CAPABILITY } from "@/lib/adminPackTablesApi";
import { useCapabilitySet } from "@/lib/useCapability";

const MSG = defineMessages({
  desc: { id: "admin.shell.reference-tables-desc", defaultMessage: "Dữ liệu tham chiếu mà nhân viên số tra khi làm việc (PL → nhóm phụ trách, use case → quy trình, kết luận → mã PL và Label). Mỗi lần lưu là một phiên bản mới, có ghi kiểm toán; quy trình đang chạy giữ dữ liệu cũ cho tới khi được phát hành lại.", description: "Mô tả dưới tiêu đề màn quản trị reference-tables" },
});

export function AdminReferenceTablesPage() {
  const { can, resolved } = useCapabilitySet();
  return (
    <AdminPage
      title={t(ADMIN_SECTION_MESSAGES.referenceTables)}
      desc={t(MSG.desc)}
      capability={PACK_TABLE_EDIT_CAPABILITY}
    >
      {resolved && can(PACK_TABLE_EDIT_CAPABILITY) && (
        <PackTablesPanel canChooseTenant={can("admin_flags.manage")} />
      )}
    </AdminPage>
  );
}
