/**
 * Typed client cho khối "Ngân sách bài dạy" trên `/admin/settings` (spec teach-compose-v2
 * OQ-RF1-1). Biên: `services/api/routes_admin_teach_lesson_settings.py` +
 * `services/runtime/teach_lesson_settings.py::describe` — mỗi dòng cùng hình dạng
 * `KbSetting` (cấu hình có kiểu dùng chung), nên dùng lại kiểu + bộ kiểm sớm của nó.
 *
 * Quyền `admin_flags.manage`, theo từng chuỗi (`tenant_id` = chuỗi ĐÍCH). Server là cổng
 * validate duy nhất; `value: null` = bỏ giá trị riêng của chuỗi, quay về mặc định.
 */
import { call, qs } from "@/lib/http";
import type { KbSetting } from "@/lib/adminKbSettingsApi";

export interface TeachLessonSettings {
  tenant_id: string;
  settings: KbSetting[];
}

export const teachLessonSettingsApi = {
  get(tenantId: string): Promise<TeachLessonSettings> {
    return call(`/admin/teach-lesson-settings${qs({ tenant_id: tenantId })}`);
  },
  set(tenantId: string, key: string, value: number | null): Promise<TeachLessonSettings> {
    return call(`/admin/teach-lesson-settings`, { method: "PUT", body: { tenant_id: tenantId, key, value } });
  },
};
