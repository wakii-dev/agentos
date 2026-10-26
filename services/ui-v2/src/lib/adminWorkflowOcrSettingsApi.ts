/**
 * Typed client cho khối "Ảnh OCR chứng từ" trên `/admin/settings` (factory S2b). Biên:
 * `services/api/routes_admin_workflow_ocr_settings.py` + `services/runtime/workflow_ocr.py` —
 * mỗi dòng cùng hình dạng `KbSetting` (cấu hình có kiểu dùng chung).
 *
 * Quyền `admin_flags.manage`, theo từng chuỗi (`tenant_id` = chuỗi ĐÍCH). Server là cổng
 * validate duy nhất; `value: null` = bỏ giá trị riêng của chuỗi, quay về mặc định 30 ngày.
 */
import { call, qs } from "@/lib/http";
import type { KbSetting } from "@/lib/adminKbSettingsApi";

export interface WorkflowOcrSettings {
  tenant_id: string;
  settings: KbSetting[];
}

export const workflowOcrSettingsApi = {
  get(tenantId: string): Promise<WorkflowOcrSettings> {
    return call(`/admin/workflow-ocr-settings${qs({ tenant_id: tenantId })}`);
  },
  set(tenantId: string, key: string, value: number | null): Promise<WorkflowOcrSettings> {
    return call(`/admin/workflow-ocr-settings`, { method: "PUT", body: { tenant_id: tenantId, key, value } });
  },
};
