/**
 * Chi tiết phiếu cho người gửi / người dạy / PIC (`/work-intake/:id`, spec work-intake T-22/T-19). Sơ đồ luồng
 * (`IntakeFlowDiagram`) cần lớp `.wi-flow` của stylesheet scoped ⇒ trang nạp work-intake.css (ghi chú T-19).
 */
import { useParams } from "react-router-dom";
import "@/styles/work-intake.css";
import { IntakeDetail } from "@/components/workIntake/IntakeDetail";

export function WorkIntakeDetailPage() {
  const { id } = useParams<{ id: string }>();
  return <IntakeDetail key={id} intakeId={id ?? ""} />;
}
