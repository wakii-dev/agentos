/**
 * Trang `/admin/domains` — danh mục lĩnh vực + quản trị tuân thủ + gán theo chuỗi
 * (quyền `domains.admin`).
 *
 * Ba khối trên MỘT trang vì chúng là một việc: lĩnh vực là danh mục, hồ sơ
 * NIST/redaction là cấu hình tuân thủ gắn vào nó, và ràng buộc theo chuỗi quyết
 * định ai được dùng. Lựa chọn lĩnh vực để xem tuân thủ là state hiển thị, sống
 * ở trang này và truyền xuống — không nhân bản dữ liệu server.
 */
import { useState } from "react";
import { AdminPage, ADMIN_SECTION_MESSAGES } from "@/components/admin/AdminPage";
import { defineMessages, t } from "@/lib/i18n";
import { DomainsPanel } from "@/components/admin/DomainsPanel";
import { DomainGovernancePanel } from "@/components/admin/DomainGovernancePanel";
import { TenantDomainsPanel } from "@/components/admin/TenantDomainsPanel";

const MSG = defineMessages({
  desc: { id: "admin.shell.domains-desc", defaultMessage: "Danh mục lĩnh vực nghiệp vụ, hồ sơ tuân thủ (NIST) và policy che dữ liệu của từng lĩnh vực, cùng việc gán lĩnh vực cho từng chuỗi.", description: "Mô tả dưới tiêu đề màn quản trị domains" },
});

export function AdminDomainsPage() {
  const [selected, setSelected] = useState<string | null>(null);

  return (
    <AdminPage
      title={t(ADMIN_SECTION_MESSAGES.domains)}
      desc={t(MSG.desc)}
      capability="domains.admin"
    >
      <div className="flex flex-col gap-8">
        <DomainsPanel selected={selected} onSelect={setSelected} />
        {selected && <DomainGovernancePanel slug={selected} />}
        <TenantDomainsPanel />
      </div>
    </AdminPage>
  );
}
