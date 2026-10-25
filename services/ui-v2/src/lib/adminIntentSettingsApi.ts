/**
 * Typed client cho khối "Định tuyến ý định" trên `/admin/settings` (TD-1964 / capability
 * registry R2b). Biên: `services/api/routes_admin_intent_settings.py` +
 * `services/runtime/intent_admin_settings.py` — mỗi dòng cùng hình dạng `KbSetting`
 * (cấu hình có kiểu dùng chung), nên dùng lại kiểu + bộ kiểm sớm của nó.
 *
 * Quyền `admin_flags.manage`, theo từng chuỗi (`tenant_id` = chuỗi ĐÍCH). Server là cổng
 * validate duy nhất; `value: null` = bỏ giá trị riêng của chuỗi, quay về mặc định.
 * Giá trị: chuỗi cho cấu hình kiểu chọn (`intent.card_language_mode`), số cho cấu hình
 * kiểu số (`intent.effectful_margin`), đúng/sai cho công tắc (`intent.decision_enabled`,
 * `intent.slot_model_fill`).
 */
import { call, qs } from "@/lib/http";
import type { KbSetting } from "@/lib/adminKbSettingsApi";

export interface IntentSettings {
  tenant_id: string;
  settings: KbSetting[];
}

export const intentSettingsApi = {
  get(tenantId: string): Promise<IntentSettings> {
    return call(`/admin/intent-settings${qs({ tenant_id: tenantId })}`);
  },
  set(tenantId: string, key: string, value: string | number | boolean | null): Promise<IntentSettings> {
    return call(`/admin/intent-settings`, { method: "PUT", body: { tenant_id: tenantId, key, value } });
  },
};
