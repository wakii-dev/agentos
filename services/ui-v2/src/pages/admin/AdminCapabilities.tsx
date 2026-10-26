/**
 * Trang `/admin/capabilities` — "Năng lực & thẻ mô tả" (spec capability-registry-orchestrator
 * T-4b màn duyệt, T-19b duyệt bản EN, R-3 hàng chờ câu ví dụ). Quyền `capabilities.admin`
 * (khớp `routes_capabilities.REVIEW_PERMISSION`); vị trí IA: một màn của khu Quản trị hệ thống
 * (`ADMIN_SECTIONS`), không thêm mục sidebar.
 */
import { useState } from "react";
import { AdminPage } from "@/components/admin/AdminPage";
import { CardReviewPanel } from "@/pages/admin/capabilities/CardReviewPanel";
import { CurationQueuePanel } from "@/pages/admin/capabilities/CurationQueuePanel";
import { RegistryPanel } from "@/pages/admin/capabilities/RegistryPanel";
import { FilterTabs } from "@/pages/admin/capabilities/reviewShared";

type Tab = "cards" | "curation" | "registry";
const TABS: { id: Tab; label: string }[] = [
  { id: "cards", label: "Thẻ năng lực" },
  { id: "curation", label: "Câu ví dụ đề xuất" },
  { id: "registry", label: "Danh mục năng lực" },
];

export function AdminCapabilitiesPage() {
  const [tab, setTab] = useState<Tab>("cards");
  return (
    <AdminPage
      title="Năng lực & thẻ mô tả"
      desc="Duyệt thẻ mô tả song ngữ mà router dùng để hiểu mỗi quy trình làm gì, sửa câu chữ, và chọn câu người dùng đã xác nhận làm ví dụ chung. Mọi quyết định được ghi kiểm toán."
      capability="capabilities.admin"
    >
      <div className="mb-5">
        <FilterTabs label="Phần của màn năng lực" options={TABS} value={tab} onChange={setTab} />
      </div>
      {tab === "cards" && <CardReviewPanel />}
      {tab === "curation" && <CurationQueuePanel />}
      {tab === "registry" && <RegistryPanel />}
    </AdminPage>
  );
}
