/**
 * Trang `/admin/capabilities` — "Năng lực & thẻ mô tả" (spec capability-registry-orchestrator
 * T-4b màn duyệt, T-19b duyệt bản EN, R-3 hàng chờ câu ví dụ). Quyền `capabilities.admin`
 * (khớp `routes_capabilities.REVIEW_PERMISSION`); vị trí IA: một màn của khu Quản trị hệ thống
 * (`ADMIN_SECTIONS`), không thêm mục sidebar.
 */
import { useState } from "react";
import { AdminPage, ADMIN_SECTION_MESSAGES } from "@/components/admin/AdminPage";
import { t, type MessageDescriptor } from "@/lib/i18n";
import { CAP_MSG as M } from "@/pages/admin/capabilities/capabilities.messages";
import { CardReviewPanel } from "@/pages/admin/capabilities/CardReviewPanel";
import { CurationQueuePanel } from "@/pages/admin/capabilities/CurationQueuePanel";
import { RegistryPanel } from "@/pages/admin/capabilities/RegistryPanel";
import { FilterTabs } from "@/pages/admin/capabilities/reviewShared";

type Tab = "cards" | "curation" | "registry";
const TABS: { id: Tab; message: MessageDescriptor }[] = [
  { id: "cards", message: M.tabCards },
  { id: "curation", message: M.tabCuration },
  { id: "registry", message: M.tabRegistry },
];

export function AdminCapabilitiesPage() {
  const [tab, setTab] = useState<Tab>("cards");
  return (
    <AdminPage
      title={t(ADMIN_SECTION_MESSAGES.capabilities)}
      desc={t(M.pageDesc)}
      capability="capabilities.admin"
    >
      <div className="mb-5">
        <FilterTabs label={t(M.tabsLabel)} options={TABS.map((o) => ({ id: o.id, label: t(o.message) }))}
          value={tab} onChange={setTab} />
      </div>
      {tab === "cards" && <CardReviewPanel />}
      {tab === "curation" && <CurationQueuePanel />}
      {tab === "registry" && <RegistryPanel />}
    </AdminPage>
  );
}
