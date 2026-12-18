/**
 * "Quản lý đăng ký Oshin số" (`/work-intake/manage`, `/work-intake/manage/:id`, spec work-intake T-22/T-19, R-18).
 * Cổng "một trong" manage | view_all nằm ở mục nav + `ROUTE_GATES` của AppShell (AD-28), không ở đây. Chi tiết
 * có sơ đồ luồng ⇒ nạp work-intake.css (ghi chú T-19).
 */
import { useParams } from "react-router-dom";
import "@/styles/work-intake.css";
import { ManageDetail } from "@/components/workIntake/ManageDetail";
import { ManageList } from "@/components/workIntake/ManageList";

export function WorkIntakeManagePage() {
  return <ManageList />;
}

export function WorkIntakeManageDetailPage() {
  const { id } = useParams<{ id: string }>();
  return <ManageDetail key={id} intakeId={id ?? ""} />;
}
