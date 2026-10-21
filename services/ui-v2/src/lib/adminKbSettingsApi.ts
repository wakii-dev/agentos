/**
 * Typed client cho panel "Kho văn bản" trên `/admin/settings` (spec kb-v2-port
 * T-16 / R-23). Biên: `services/api/routes_admin_kb_settings.py` +
 * `services/runtime/kb_settings_store.py::describe`.
 *
 * Quyền `admin_flags.manage`. Server là cổng validate duy nhất (kiểu, khoảng, lựa
 * chọn, quan hệ giữa các trường) — FE chỉ chặn sớm để đỡ một vòng 422.
 * Tên file KHÔNG bắt đầu bằng `kb` để không rơi vào vùng file của T-17 (`lib/kb*.ts`).
 */
import { call } from "@/lib/http";

export type KbSettingKind = "int" | "float" | "bool" | "enum" | "str";
export type KbSettingValue = number | boolean | string;
/** `db` đã lưu trên Portal · `env` seed môi trường · `default` mặc định code · `invalid` dòng DB hỏng. */
export type KbSettingSource = "db" | "env" | "default" | "invalid";

export interface KbSetting {
  key: string;
  env_key: string;
  group: string;
  kind: KbSettingKind;
  value: KbSettingValue;
  source: KbSettingSource;
  seed_value: KbSettingValue;
  seed_source: "env" | "default";
  read_only: boolean;
  minimum: number | null;
  maximum: number | null;
  min_exclusive: boolean;
  choices: string[];
  max_len: number | null;
  unit: string;
  /** Chỉ có khi `source="invalid"`: chữ đang nằm trong DB. */
  stored_raw: string | null;
  error: string | null;
}

/** Kiểm sớm phía client — cùng luật với `admin_settings.coerce_setting`. Trả `""` khi hợp lệ. */
export function settingInputError(s: KbSetting, value: KbSettingValue): string {
  if (s.kind === "int" || s.kind === "float") {
    if (typeof value !== "number" || !Number.isFinite(value)) return "Cần một số.";
    if (s.kind === "int" && !Number.isInteger(value)) return "Cần một số nguyên.";
    if (s.minimum !== null && (s.min_exclusive ? value <= s.minimum : value < s.minimum)) {
      return `Phải ${s.min_exclusive ? ">" : "≥"} ${s.minimum}.`;
    }
    if (s.maximum !== null && value > s.maximum) return `Phải ≤ ${s.maximum}.`;
    return "";
  }
  if (s.kind === "enum") return s.choices.includes(String(value)) ? "" : "Giá trị không có trong danh sách.";
  if (s.kind === "str" && s.max_len !== null && String(value).length > s.max_len) {
    return `Tối đa ${s.max_len} ký tự.`;
  }
  return "";
}

export const kbSettingsApi = {
  async list(): Promise<KbSetting[]> {
    const r = await call<{ settings?: KbSetting[] }>(`/admin/kb-settings`);
    return r.settings ?? [];
  },
  set(key: string, value: KbSettingValue): Promise<KbSetting> {
    return call(`/admin/kb-settings/${encodeURIComponent(key)}`, { method: "PUT", body: { value } });
  },
};
