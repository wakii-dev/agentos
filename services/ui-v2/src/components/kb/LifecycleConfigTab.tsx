/**
 * Tab "Cấu hình vòng đời" (spec kb-doc-faq-lifecycle D-7, D-15, R-20): mã lý do huỷ,
 * ngưỡng cảnh báo, thiết lập vòng đời. KHÔNG có quản lý thành viên phòng ban: ADR-0097 —
 * cấp + phòng ban đọc từ hệ thống định danh (SSO/IAM → Keycloak), AgentOS không giữ dữ
 * liệu phân quyền; người dùng xem quyền của mình ở thẻ "Quyền của tôi" (tab Văn bản).
 *
 * Mọi giá trị là DỮ LIỆU theo đơn vị/phòng ban, ghi qua `/kb/admin/*` (quyền `kb.admin`;
 * audit ở server). Mỗi mục tự đọc danh sách: server từ chối (403) ⇒ mục đó hiện câu chỉ
 * đọc thay vì im lặng trống; lỗi ghi hiện ngay tại mục (`message_vi` của server).
 */
import { CancelReasonSection } from "@/components/kb/CancelReasonSection";
import { LifecycleSettingSection } from "@/components/kb/LifecycleSettingSection";
import { ThresholdSection } from "@/components/kb/ThresholdSection";

export function LifecycleConfigTab() {
  return (
    <div className="flex flex-col gap-5">
      <CancelReasonSection />
      <ThresholdSection />
      <LifecycleSettingSection />
    </div>
  );
}
