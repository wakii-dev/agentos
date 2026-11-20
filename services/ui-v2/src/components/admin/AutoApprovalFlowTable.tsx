/**
 * Bảng bước duyệt của MỘT quy trình (thẻ "Tự duyệt", spec approval-policy-admin R-9, #2290): mỗi dòng
 * một bước (`AutoApprovalFlowRow`), mỗi chuỗi một cột chế độ sửa ngay trong ô. Cột chuỗi = hợp các
 * chuỗi của mọi bước, theo thứ tự xuất hiện; bước chưa cài ở một chuỗi thì ô đó ghi "Chưa cài".
 * Màn hẹp: `AdminTable` cuộn ngang trong khung.
 */
import { useState } from "react";
import { AdminTable, SavedNote } from "@/components/admin/adminUi";
import { AutoApprovalFlowRow } from "@/components/admin/AutoApprovalFlowRow";
import { AUTO_APPROVAL_MSG as M } from "@/components/admin/autoApproval.messages";
import type { AutoApprovalFlow } from "@/lib/adminAutoApprovalApi";
import { t } from "@/lib/i18n";

export function AutoApprovalFlowTable({
  flow, tenantLabel,
}: {
  flow: AutoApprovalFlow;
  tenantLabel: (tenantId: string) => string;
}) {
  const [saved, setSaved] = useState("");
  const tenantIds = [...new Set(flow.steps.flatMap((s) => s.tenants.map((tn) => tn.tenant_id)))];
  const columns = [t(M.colStep), t(M.colTool), t(M.colWritesAs), ...tenantIds.map(tenantLabel), t(M.colActions)];
  return (
    <section aria-label={t(M.flowTableAria, { name: flow.name })} className="flex flex-col gap-3">
      <SavedNote message={saved} />
      <AdminTable caption={t(M.tableCaption, { name: flow.name })} columns={columns}
        minWidth={`${48 + tenantIds.length * 14}rem`}>
        {flow.steps.map((s) => (
          <AutoApprovalFlowRow key={s.step_id} flowKey={flow.flow_key} step={s} tenantIds={tenantIds}
            tenantLabel={tenantLabel} onSaved={setSaved} />
        ))}
      </AdminTable>
    </section>
  );
}
